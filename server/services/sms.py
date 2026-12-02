"""SMS delivery for OTP codes and deadline reminders.

``SMS_PROVIDER=console`` (the default) logs the message and sends nothing. This
is what you use for local development: the OTP appears in the API response and
in the server log. Set ``SMS_PROVIDER=msg91`` with the three MSG91 values to
send real SMS in India.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import requests

from server.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SMSResult:
    sent: bool
    provider: str
    error: str | None = None


def _send_msg91(phone: str, message: str) -> SMSResult:
    settings = get_settings()
    if not settings.msg91_auth_key:
        return SMSResult(False, "msg91", "MSG91_AUTH_KEY is not configured")
    payload = {
        "authkey": settings.msg91_auth_key,
        "mobiles": "91" + phone.removeprefix("+91"),
        "message": message,
        "sender": settings.msg91_sender_id or "NYAYAD",
        "route": "4",
        "country": "91",
    }
    try:
        response = requests.post(
            "https://control.msg91.com/api/sendhttp.php",
            data=payload,
            timeout=15,
        )
        response.raise_for_status()
        return SMSResult(True, "msg91")
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning("MSG91 SMS failed: %s", exc)
        return SMSResult(False, "msg91", "SMS could not be sent right now")


def send_sms(phone: str, message: str) -> SMSResult:
    settings = get_settings()
    if settings.sms_provider == "msg91":
        return _send_msg91(phone, message)
    if settings.is_production:
        # Never print one-time codes or notice details to production logs. A
        # production deployment must configure a real SMS provider.
        logger.error(
            "SMS_PROVIDER=console in production; refusing to log a message for %s",
            phone[:3] + " ******" + phone[-4:],
        )
        return SMSResult(False, "console", "SMS is not configured")
    logger.info("[SMS console] to=%s message=%s", phone, message)
    return SMSResult(True, "console")


def send_otp(phone: str, code: str) -> SMSResult:
    return send_sms(
        phone,
        f"{code} is your NyayaDost verification code. It expires in "
        f"{get_settings().otp_ttl_minutes} minutes. Do not share it.",
    )


def send_deadline_reminder(phone: str, case_title: str, label: str, due: str, days: int) -> SMSResult:
    when = "today" if days == 0 else f"in {days} day{'s' if days != 1 else ''}"
    return send_sms(
        phone,
        f"NyayaDost reminder: {case_title} — {label} is due {when} ({due}). "
        "Open the app or call 15100 for free legal aid.",
    )
