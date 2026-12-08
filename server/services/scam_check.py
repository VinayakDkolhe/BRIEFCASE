"""Scam and authenticity red-flag detector for Indian legal/civic notices.

Helps senior citizens and gig workers spot fraudulent WhatsApp threats
(such as fake "digital arrest", CBI/Customs impersonation, or personal UPI
payment demands) while reminding users how to verify real notices safely.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache

from server.config import get_settings
from server.services.localization import normalize_language

_SCAM_RULES: tuple[tuple[re.Pattern[str], float, str, str], ...] = (
    (
        re.compile(r"digital\s+arrest|virtual\s+custody|skype\s+interrogation|video\s+call\s+statement", re.I),
        4.5,
        "sig_digital",
        "Mentions 'digital arrest' or video interrogation — Indian police and courts never conduct digital arrests.",
    ),
    (
        re.compile(r"\b(upi|gpay|google\s*pay|phonepe|paytm|qr\s*code)\b", re.I),
        3.5,
        "sig_upi",
        "Asks for payment via personal UPI / QR / wallet instead of an official court or bank portal.",
    ),
    (
        re.compile(r"(within\s+[12]\s+hours?|immediately\s+or\s+police\s+raid|arrest\s+warrant\s+issued\s+today)", re.I),
        3.5,
        "sig_panic",
        "Uses extreme 1–2 hour arrest threats to force panic payment before you can verify.",
    ),
    (
        re.compile(r"(cbi|enforcement\s+directorate|customs\s+parcel|fedex\s+drugs|narcotics\s+parcel)", re.I),
        4.0,
        "sig_agency",
        "Claims a CBI, Customs, or FedEx parcel seizure — a very common impersonation scam.",
    ),
    (
        re.compile(r"(pay\s+settlement\s+fee\s+to\s+close\s+fir|quash\s+warrant\s+online)", re.I),
        4.0,
        "sig_quash",
        "Claims an FIR or arrest warrant can be closed by paying an online settlement fee.",
    ),
)

_AUTHENTICITY_POSITIVE: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(registered\s+post|speed\s+post|advocate|bar\s+council|enrollment\s+no)", re.I),
        "References an advocate or formal postal/statutory notice format.",
    ),
    (
        re.compile(r"(section\s+138|transfer\s+of\s+property|consumer\s+protection|sarfaesi|motor\s+vehicles|cgst)", re.I),
        "Cites specific Indian statutory sections with standard 7–30 day reply windows.",
    ),
)


@dataclass(frozen=True, slots=True)
class ScamCheckResult:
    risk_level: str  # "low" | "caution" | "high_scam_risk"
    score: float
    signals: list[str]
    verification_steps: list[str]
    summary: str
    provider: str = "briefcase-scam-guard"
    is_mock: bool = False


@lru_cache(maxsize=1)
def _load_scam_i18n() -> dict[str, dict[str, object]]:
    path = get_settings().data_dir / "i18n_backend.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        scam = raw.get("scam_check", {}) if isinstance(raw, dict) else {}
        return scam if isinstance(scam, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def check_notice_authenticity(text: str, language: str = "en") -> ScamCheckResult:
    """Analyze notice text for common Indian scam / fake-notice patterns."""
    code = normalize_language(language)
    cleaned = (text or "").strip()
    localized = _load_scam_i18n().get(code, {})
    loc_signals = localized.get("signals", {}) if isinstance(localized, dict) else {}
    if not isinstance(loc_signals, dict):
        loc_signals = {}

    score = 0.0
    signals: list[str] = []

    for pattern, weight, sig_key, reason in _SCAM_RULES:
        if pattern.search(cleaned):
            score += weight
            signals.append(str(loc_signals.get(sig_key) or reason))

    positive_hits = 0
    for pattern, _desc in _AUTHENTICITY_POSITIVE:
        if pattern.search(cleaned):
            positive_hits += 1

    # Check if a demand asks for money without a physical postal address or reference
    if re.search(r"(rs\.?|inr|₹)\s*[\d,]+", cleaned, re.I) and not re.search(
        r"(address|road|street|sector|nagar|pin|court|branch|ward\s+office)", cleaned, re.I
    ):
        score += 1.5
        signals.append(
            str(
                loc_signals.get("sig_no_addr")
                or "Demands money without clearly stating an official branch, court, or office address."
            )
        )

    if score >= 4.0:
        risk_level = "high_scam_risk"
        summary = (
            "High scam warning: this message matches common fake-notice or 'digital arrest' patterns. "
            "Do NOT transfer money or share OTP/Aadhaar over phone or video call."
        )
    elif score >= 1.5 or positive_hits == 0:
        risk_level = "caution"
        summary = (
            "Verify carefully: some standard official markers are missing or ambiguous. "
            "Confirm directly with the sender's official office, bank branch, or eCourts before paying."
        )
    else:
        risk_level = "low"
        summary = (
            "Standard notice structure detected. Still verify amounts, dates, and advocate/office details "
            "before sending money or replying."
        )

    steps = [
        "Verify court cases on services.ecourts.gov.in or challans on echallan.parivahan.gov.in.",
        "Never pay money to personal UPI IDs or callers claiming 'digital arrest' or police verification.",
        "Report suspected cyber/WhatsApp scams immediately to Helpline 1930 or cybercrime.gov.in (or call 15100 for legal aid).",
    ]
    localized = _load_scam_i18n().get(code, {})
    if isinstance(localized, dict):
        loc_sum = localized.get(risk_level)
        if isinstance(loc_sum, str) and loc_sum.strip():
            summary = loc_sum
        loc_steps = localized.get("steps")
        if isinstance(loc_steps, list) and loc_steps:
            steps = [str(item) for item in loc_steps]
    return ScamCheckResult(
        risk_level=risk_level,
        score=round(score, 2),
        signals=signals,
        verification_steps=steps,
        summary=summary,
    )
