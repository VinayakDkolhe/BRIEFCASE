"""Phone OTP authentication and account lifecycle.

Flow:
1. ``request_otp`` normalises the phone, rate-limits the request, stores a
   hashed 6-digit code, and sends it by SMS (or logs it in development).
2. ``verify_otp`` checks the newest code, limits wrong guesses, creates the user
   on first login, and issues an opaque session token in an HttpOnly cookie.
3. ``get_user_from_token`` resolves the cookie or an ``Authorization: Bearer``
   header on later requests.

The raw OTP and the raw session token are never stored. Only keyed hashes are.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db_models import AuthSession, Case, Document, OtpCode, User, utcnow
from server.errors import AppError, RateLimitError
from server.security import (
    encrypt_text,
    generate_otp,
    generate_session_token,
    hash_ip,
    hash_otp,
    hash_session_token,
    mask_phone,
    normalize_phone,
    otp_matches,
    phone_hash,
)
from server.services.audit import client_ip, write_audit
from server.services.ratelimit import client_identifier, get_rate_limiter
from server.services.sms import send_otp

logger = logging.getLogger(__name__)

OTP_PHONE_LIMIT = 5
OTP_PHONE_WINDOW = 15 * 60
OTP_IP_LIMIT = 20
OTP_IP_WINDOW = 60 * 60


def _check_rate(key: str, limit: int, window: int, request: Request) -> None:
    result = get_rate_limiter().check(key, limit, window)
    if not result.allowed:
        raise RateLimitError(result.retry_after)


def normalize_or_raise(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except ValueError as exc:
        raise AppError(
            "invalid_phone",
            "Enter a valid 10-digit Indian mobile number.",
            hint="For example, 98765 43210. We use it only to sign you in.",
            status_code=422,
        ) from exc


def serialize_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "phone": mask_phone(decrypt_phone(user)),
        "language": user.language,
        "created_at": user.created_at.isoformat(),
    }


def decrypt_phone(user: User) -> str:
    from server.security import decrypt_text

    return decrypt_text(user.phone_enc)


def request_otp(db: Session, phone_raw: str, request: Request | None) -> dict[str, Any]:
    settings = get_settings()
    phone = normalize_or_raise(phone_raw)
    digest = phone_hash(phone)

    ip = client_ip(request) or (client_identifier(request) if request else "unknown")
    _check_rate(f"otp:phone:{digest}", OTP_PHONE_LIMIT, OTP_PHONE_WINDOW, request)  # type: ignore[arg-type]
    _check_rate(f"otp:ip:{ip}", OTP_IP_LIMIT, OTP_IP_WINDOW, request)  # type: ignore[arg-type]

    now = utcnow()
    # A new code invalidates every older unused code for this phone.
    db.execute(
        update(OtpCode)
        .where(OtpCode.phone_hash == digest, OtpCode.consumed_at.is_(None))
        .values(consumed_at=now)
    )

    code = generate_otp()
    row = OtpCode(
        phone_hash=digest,
        code_hash=hash_otp(digest, code),
        expires_at=now + timedelta(minutes=settings.otp_ttl_minutes),
        max_attempts=settings.otp_max_attempts,
        request_ip_hash=hash_ip(client_ip(request)),
    )
    db.add(row)
    write_audit(
        db,
        action="auth.otp_requested",
        entity_type="user",
        user_id=None,
        request=request,
        actor_type="guest",
    )
    db.commit()

    result = send_otp(phone, code)
    if not result.sent:
        row.consumed_at = utcnow()
        db.commit()
        raise AppError(
            "sms_failed",
            "We could not send the code right now.",
            hint="Please try again in a minute. If it keeps failing, use the offline notice explainer.",
            status_code=503,
        )

    payload: dict[str, Any] = {
        "sent": True,
        "phone": mask_phone(phone),
        "expires_in_seconds": settings.otp_ttl_minutes * 60,
        "provider": result.provider,
    }
    # Only expose the code in local development. Never in production.
    if settings.otp_dev_mode and not settings.is_production:
        payload["dev_code"] = code
        logger.info("[DEV OTP] %s -> %s", mask_phone(phone), code)
    return payload


def _new_session(db: Session, user: User, request: Request | None) -> tuple[str, AuthSession]:
    settings = get_settings()
    token = generate_session_token()
    now = utcnow()
    session = AuthSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        expires_at=now + timedelta(days=settings.session_ttl_days),
        ip_hash=hash_ip(client_ip(request)),
        user_agent=(request.headers.get("user-agent", "")[:255] if request else None),
    )
    db.add(session)
    db.flush()
    return token, session


def verify_otp(
    db: Session, phone_raw: str, code: str, request: Request | None
) -> tuple[User, str]:
    phone = normalize_or_raise(phone_raw)
    digest = phone_hash(phone)
    now = utcnow()

    row = db.scalars(
        select(OtpCode)
        .where(OtpCode.phone_hash == digest, OtpCode.consumed_at.is_(None))
        .order_by(OtpCode.created_at.desc())
        .limit(1)
    ).first()

    if row is None:
        raise AppError(
            "otp_not_found",
            "That code is no longer valid.",
            hint="Request a new code and try again.",
            status_code=400,
        )
    if row.expires_at <= now:
        row.consumed_at = now
        db.commit()
        raise AppError(
            "otp_expired",
            "That code has expired.",
            hint="Request a new code and enter it within a few minutes.",
            status_code=400,
        )
    if row.attempts >= row.max_attempts:
        raise AppError(
            "otp_attempts",
            "Too many wrong attempts for this code.",
            hint="Request a new code and try again.",
            status_code=429,
        )
    if not otp_matches(digest, code.strip(), row.code_hash):
        row.attempts += 1
        db.commit()
        raise AppError(
            "otp_incorrect",
            "That code does not match.",
            hint="Check the six digits and try again.",
            status_code=400,
        )

    row.consumed_at = now
    user = db.scalars(select(User).where(User.phone_hash == digest)).first()
    if user is None:
        user = User(phone_hash=digest, phone_enc=encrypt_text(phone))
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            # Another request created the same user a moment earlier.
            db.rollback()
            user = db.scalars(select(User).where(User.phone_hash == digest)).first()
            if user is None:
                raise
    elif user.deleted_at is not None:
        # Logging in within the grace period cancels the pending deletion. Cases
        # and documents that were hidden by that same account deletion share the
        # account's purge timestamp, so restore exactly those rows.
        previous_purge = user.purge_after
        user.deleted_at = None
        user.purge_after = None
        if previous_purge is not None:
            db.execute(
                update(Case)
                .where(Case.user_id == user.id, Case.purge_after == previous_purge)
                .values(deleted_at=None, purge_after=None)
            )
            db.execute(
                update(Document)
                .where(
                    Document.user_id == user.id,
                    Document.purge_after == previous_purge,
                )
                .values(deleted_at=None, purge_after=None)
            )

    user.last_seen_at = now
    token, session = _new_session(db, user, request)
    write_audit(
        db,
        action="auth.login",
        entity_type="user",
        user_id=user.id,
        entity_id=user.id,
        request=request,
    )
    db.commit()
    return user, token


def get_user_from_token(
    db: Session, token: str | None, request: Request | None = None
) -> tuple[User, AuthSession] | None:
    if not token:
        return None
    now = utcnow()
    session = db.scalars(
        select(AuthSession).where(
            AuthSession.token_hash == hash_session_token(token),
            AuthSession.revoked_at.is_(None),
        )
    ).first()
    if session is None or session.expires_at <= now:
        return None
    user = db.get(User, session.user_id)
    if user is None or user.deleted_at is not None:
        return None
    # Touch at most once every five minutes to avoid a write on every request.
    if session.last_seen_at is None or (now - session.last_seen_at) > timedelta(minutes=5):
        session.last_seen_at = now
        user.last_seen_at = now
        db.commit()
    return user, session


def read_session_token(request: Request) -> str | None:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        return token
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header.split(" ", 1)[1].strip()
    return None


def revoke_session(db: Session, token: str | None) -> None:
    if not token:
        return
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.token_hash == hash_session_token(token),
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    db.commit()


def revoke_all_sessions(db: Session, user_id: str) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def soft_delete_user(db: Session, user: User, request: Request | None) -> str:
    """Mark the account and its content for deletion after the grace period."""
    settings = get_settings()
    now = utcnow()
    purge_after = now + timedelta(days=settings.deletion_grace_days)

    user.deleted_at = now
    user.purge_after = purge_after
    revoke_all_sessions(db, user.id)

    db.execute(
        update(Case)
        .where(Case.user_id == user.id, Case.deleted_at.is_(None))
        .values(deleted_at=now, purge_after=purge_after)
    )
    db.execute(
        update(Document)
        .where(Document.user_id == user.id, Document.deleted_at.is_(None))
        .values(deleted_at=now, purge_after=purge_after)
    )
    write_audit(
        db,
        action="account.delete_requested",
        entity_type="user",
        user_id=None,  # The link is removed when the purge runs.
        entity_id=user.id,
        request=request,
        meta={"purge_after": purge_after.isoformat()},
    )
    db.commit()
    return purge_after.isoformat()


def export_user_data(db: Session, user: User) -> dict[str, Any]:
    from server.security import decrypt_text

    cases = db.scalars(
        select(Case).where(Case.user_id == user.id, Case.deleted_at.is_(None))
    ).all()
    documents = db.scalars(
        select(Document).where(
            Document.user_id == user.id, Document.deleted_at.is_(None)
        )
    ).all()
    payload: dict[str, Any] = {
        "account": serialize_user(user),
        "cases": [],
        "documents": [],
    }
    for case in cases:
        payload["cases"].append(
            {
                "id": case.id,
                "title": decrypt_text(case.title_enc),
                "notice_type": case.notice_type,
                "language": case.language,
                "status": case.status,
                "created_at": case.created_at.isoformat(),
                "analysis": decrypt_text(case.analysis_enc),
            }
        )
    for document in documents:
        payload["documents"].append(
            {
                "id": document.id,
                "case_id": document.case_id,
                "filename": decrypt_text(document.filename_enc),
                "mime_type": document.mime_type,
                "size_bytes": document.size_bytes,
                "status": document.status,
                "created_at": document.created_at.isoformat(),
            }
        )
    return payload
