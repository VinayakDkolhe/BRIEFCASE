"""Ephemeral 24-hour read-only Family Caregiver summary links."""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_IST = timezone(timedelta(hours=5, minutes=30))
_TTL_SECONDS = 24 * 3600
_MAX_SHARES = 500


@dataclass(frozen=True, slots=True)
class CaregiverBrief:
    token: str
    notice_title: str
    notice_type: str
    language: str
    summary_body: str
    deadline_date: str | None
    urgency_label: str
    next_steps: tuple[str, ...]
    created_at: str
    expires_at: str
    expires_mono: float


_STORE: OrderedDict[str, CaregiverBrief] = OrderedDict()


def _prune() -> None:
    now = time.monotonic()
    expired = [k for k, v in _STORE.items() if now > v.expires_mono]
    for key in expired:
        _STORE.pop(key, None)


def create_share_summary(
    *,
    notice_title: str,
    notice_type: str,
    language: str,
    summary_body: str,
    deadline_date: str | None = None,
    urgency_label: str = "",
    next_steps: list[str] | None = None,
) -> CaregiverBrief:
    """Create a 24-hour read-only summary brief for a trusted family member."""
    _prune()
    token = secrets.token_urlsafe(12)
    now_ist = datetime.now(_IST)
    exp_ist = now_ist + timedelta(seconds=_TTL_SECONDS)
    brief = CaregiverBrief(
        token=token,
        notice_title=notice_title.strip()[:160],
        notice_type=notice_type.strip()[:60],
        language=language,
        summary_body=summary_body.strip()[:4000],
        deadline_date=deadline_date.strip()[:40] if deadline_date else None,
        urgency_label=urgency_label.strip()[:80],
        next_steps=tuple(s.strip()[:280] for s in (next_steps or []) if s.strip())[:6],
        created_at=now_ist.strftime("%d %b %Y, %I:%M %p IST"),
        expires_at=exp_ist.strftime("%d %b %Y, %I:%M %p IST"),
        expires_mono=time.monotonic() + _TTL_SECONDS,
    )
    _STORE[token] = brief
    while len(_STORE) > _MAX_SHARES:
        _STORE.popitem(last=False)
    return brief


def get_share_summary(token: str) -> CaregiverBrief | None:
    """Look up an active Caregiver Brief by token, returning None if missing or expired."""
    _prune()
    brief = _STORE.get(token)
    if brief is None or time.monotonic() > brief.expires_mono:
        _STORE.pop(token, None)
        return None
    return brief
