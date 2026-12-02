"""Deadline reminders.

The worker runs this every 15 minutes. For each pending deadline it checks
whether today matches one of the reminder offsets (7, 3, 1, 0 days by default)
and sends at most one message per offset per deadline. The unique constraint in
the ``reminders`` table makes duplicate sends impossible even if two workers
run at the same time.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db_models import Case, Deadline, Reminder, User, utcnow
from server.security import decrypt_text
from server.services.sms import send_deadline_reminder

logger = logging.getLogger(__name__)


def _today_ist():
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def send_due_reminders(db: Session) -> int:
    settings = get_settings()
    today = _today_ist()
    offsets = set(settings.reminder_offsets)
    if not offsets:
        return 0
    horizon = today + timedelta(days=max(offsets))

    rows = db.execute(
        select(Deadline, Case, User)
        .join(Case, Deadline.case_id == Case.id)
        .join(User, Deadline.user_id == User.id)
        .where(
            Deadline.status == "pending",
            Deadline.deleted_at.is_(None),
            Deadline.due_date >= today,
            Deadline.due_date <= horizon,
            Case.deleted_at.is_(None),
            User.deleted_at.is_(None),
        )
    ).all()

    sent = 0
    for deadline, case, user in rows:
        days = (deadline.due_date - today).days
        if days not in offsets:
            continue
        existing = db.scalars(
            select(Reminder).where(
                Reminder.deadline_id == deadline.id,
                Reminder.offset_days == days,
                Reminder.channel == settings.sms_provider,
            )
        ).first()
        if existing is not None:
            continue

        reminder = Reminder(
            deadline_id=deadline.id,
            user_id=user.id,
            offset_days=days,
            channel=settings.sms_provider,
            status="pending",
        )
        db.add(reminder)
        try:
            db.flush()
        except Exception:
            # Another worker created it first; skip quietly.
            db.rollback()
            continue

        phone = decrypt_text(user.phone_enc)
        result = send_deadline_reminder(
            phone,
            decrypt_text(case.title_enc),
            deadline.label,
            deadline.due_date.strftime("%d/%m/%Y"),
            days,
        )
        reminder.status = "sent" if result.sent else "failed"
        reminder.error = result.error
        reminder.sent_at = utcnow() if result.sent else None
        if result.sent:
            sent += 1
        db.commit()

    logger.info("Reminder run finished: %s message(s) sent", sent)
    return sent
