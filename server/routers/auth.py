"""Phone OTP login, account export, and account deletion."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db import get_db
from server.models import (
    AuthLoginResponse,
    AuthMeResponse,
    OtpRequest,
    OtpRequestResponse,
    OtpVerifyRequest,
    UserResponse,
)
from server.routers.deps import current_user_optional, require_user
from server.services.auth import (
    export_user_data,
    read_session_token,
    request_otp,
    revoke_session,
    serialize_user,
    soft_delete_user,
    verify_otp,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_days * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


@router.post("/request-otp", response_model=OtpRequestResponse)
def request_login_code(
    payload: OtpRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> OtpRequestResponse:
    return OtpRequestResponse(**request_otp(db, payload.phone, request))


@router.post("/verify-otp", response_model=AuthLoginResponse)
def verify_login_code(
    payload: OtpVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthLoginResponse:
    user, token = verify_otp(db, payload.phone, payload.code, request)
    _set_session_cookie(response, token)
    return AuthLoginResponse(user=UserResponse(**serialize_user(user)))


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    revoke_session(db, read_session_token(request))
    _clear_session_cookie(response)
    return {"ok": True}


@router.get("/me", response_model=AuthMeResponse)
def me(user=Depends(current_user_optional)) -> AuthMeResponse:  # noqa: ANN001
    if user is None:
        return AuthMeResponse(user=None)
    return AuthMeResponse(user=UserResponse(**serialize_user(user)))


@router.get("/account/export")
def export_account(
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> dict:
    return export_user_data(db, user)


@router.delete("/account")
def delete_account(
    request: Request,
    response: Response,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> dict:
    purge_after = soft_delete_user(db, user, request)
    _clear_session_cookie(response)
    return {
        "ok": True,
        "purge_after": purge_after,
        "message": (
            "Your account is scheduled for deletion. Sign in again within the "
            "grace period to cancel it."
        ),
    }
