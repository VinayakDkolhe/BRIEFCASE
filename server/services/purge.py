"""Data retention and hard deletion.

Soft deletes start a grace period. This worker is the only place that removes
rows and objects for good:

- accounts and cases past ``purge_after`` are deleted, including their documents,
- storage objects are deleted before the database rows,
- expired OTPs and old sessions are cleaned up,
- audit rows older than ``AUDIT_RETENTION_DAYS`` are kept but de-identified.

Run it daily from the worker; it is safe to run more often.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db_models import (
    AuditLog,
    AuthSession,
    Case,
    Document,
    OtpCode,
    User,
    utcnow,
)
from server.services.object_store import get_object_store

logger = logging.getLogger(__name__)


def purge_expired(db: Session) -> dict[str, int]:
    settings = get_settings()
    now = utcnow()
    counts = {"objects": 0, "documents": 0, "cases": 0, "users": 0}

    # 1. Delete files whose retention has ended, or whose parent is ending.
    documents = db.scalars(
        select(Document).where(
            or_(
                Document.purge_after <= now,
                Document.case_id.in_(
                    select(Case.id).where(Case.purge_after <= now)
                ),
                Document.user_id.in_(
                    select(User.id).where(User.purge_after <= now)
                ),
            )
        )
    ).all()
    store = get_object_store()
    for document in documents:
        if document.storage_key:
            store.delete(document.storage_key)
            counts["objects"] += 1

    if documents:
        db.execute(
            delete(Document).where(Document.id.in_([d.id for d in documents]))
        )
        counts["documents"] = len(documents)

    # 2. Delete cases past the grace period. Their deadlines and reminders
    #    are removed by the database cascade.
    cases = db.scalars(select(Case).where(Case.purge_after <= now)).all()
    for case in cases:
        db.delete(case)
    counts["cases"] = len(cases)

    # 3. Delete accounts past the grace period. Their remaining cases and
    #    documents cascade.
    users = db.scalars(select(User).where(User.purge_after <= now)).all()
    for user in users:
        db.delete(user)
    counts["users"] = len(users)

    # 4. Housekeeping: expired OTPs and old sessions.
    db.execute(delete(OtpCode).where(OtpCode.expires_at < now - timedelta(days=1)))
    db.execute(delete(AuthSession).where(AuthSession.expires_at < now - timedelta(days=7)))

    # 5. Keep audit history but remove the link to the person.
    cutoff = now - timedelta(days=settings.audit_retention_days)
    db.execute(
        update(AuditLog)
        .where(AuditLog.created_at < cutoff)
        .values(user_id=None, meta={})
    )

    db.commit()
    logger.info("Purge finished: %s", counts)
    return counts
