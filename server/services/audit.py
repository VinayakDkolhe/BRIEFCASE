"""Append-only audit trail.

Audit rows are never edited or deleted through the API. The purge worker keeps
them for ``AUDIT_RETENTION_DAYS`` and then removes the link to the user and the
free-form metadata, so the record survives without identifying anyone.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db_models import AuditLog
from server.security import hash_ip


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    if get_settings().trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first[:80]
    return request.client.host if request.client else None


def _safe_meta(meta: dict[str, Any] | None) -> dict[str, Any]:
    """Only keep small scalar values; never store document text or phone numbers."""
    if not meta:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in meta.items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            cleaned[str(key)[:60]] = value if not isinstance(value, str) else value[:200]
    return cleaned


def write_audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    user_id: str | None = None,
    entity_id: str | None = None,
    request: Request | None = None,
    actor_type: str = "user",
    meta: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            actor_type=actor_type,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            ip_hash=hash_ip(client_ip(request)),
            user_agent=(request.headers.get("user-agent", "")[:255] if request else None),
            meta=_safe_meta(meta),
        )
    )
