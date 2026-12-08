"""Curated demo content: sample notices, NyayaGuide articles, and legal aid.

The JSON files live under ``server/data`` and are loaded once per process. Every
loader validates the shape it needs and degrades to a small, honest fallback
rather than crashing a request. Sample notice dates are rendered relative to
today so the demo always has a live-looking deadline.
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from server.config import get_settings
from server.models import (
    DistrictOption,
    GuideResponse,
    GuideStep,
    GuideTimelineItem,
    LegalAidOptionsResponse,
    LegalAidResponse,
    SampleNotice,
    StateOption,
)
from server.services.localization import LocaleStore, get_locale_store, normalize_language
from server.services.simplifier import format_indian_date, today_ist

logger = logging.getLogger(__name__)

_DATE_TOKEN = re.compile(r"\{\{\s*(today|days_ago|days_ahead)\s*(?::\s*(\d{1,5})\s*)?\}\}")
MAX_SAMPLES = 12


@dataclass(frozen=True, slots=True)
class GuideArticle:
    notice_type: str
    title: str
    overview: str
    steps: tuple[tuple[str, str], ...]
    documents: tuple[str, ...]
    timeline: tuple[tuple[str, str], ...]
    mistakes: tuple[str, ...]
    lawyer_flags: tuple[str, ...]
    reply_points: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LegalAidCoord:
    district: str
    state: str
    lat: float
    lon: float
    address: str
    phone: str


@dataclass(frozen=True, slots=True)
class LegalAidDirectory:
    helpline: str
    website: str
    note: str
    states: dict[str, tuple[str, ...]]
    coordinates: tuple[LegalAidCoord, ...] = ()


def _safe_format(template: str, values: dict[str, str]) -> str:
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        result = template
        for key, value in values.items():
            result = result.replace("{" + key + "}", value)
        return result


def render_date_tokens(text: str) -> str:
    today = today_ist()

    def replace(match: re.Match[str]) -> str:
        kind = match.group(1)
        amount = int(match.group(2) or 0)
        if kind == "days_ago":
            return format_indian_date(today - timedelta(days=amount))
        if kind == "days_ahead":
            return format_indian_date(today + timedelta(days=amount))
        return format_indian_date(today)

    return _DATE_TOKEN.sub(replace, text)


@lru_cache(maxsize=1)
def _load_samples() -> tuple[SampleNotice, ...]:
    path = get_settings().data_dir / "samples.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        logger.error("Could not load sample notices: %s", exc)
        return ()
    if not isinstance(raw, list):
        logger.error("samples.json must contain a list")
        return ()

    samples: list[SampleNotice] = []
    for index, item in enumerate(raw[:MAX_SAMPLES]):
        if not isinstance(item, dict):
            continue
        try:
            samples.append(
                SampleNotice(
                    id=str(item.get("id") or f"sample-{index + 1}"),
                    title=str(item.get("title") or "Sample notice"),
                    description=str(item.get("description") or ""),
                    notice_type=cast(Any, str(item.get("notice_type") or "generic")),
                    text=render_date_tokens(str(item.get("text") or "")),
                )
            )
        except Exception as exc:  # pragma: no cover - validation guard
            logger.warning("Skipping malformed sample %s: %s", index, exc)
    return tuple(samples)


def get_samples() -> list[SampleNotice]:
    return list(_load_samples())


@lru_cache(maxsize=1)
def _load_guides() -> dict[str, GuideArticle]:
    path = get_settings().data_dir / "guides.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        logger.error("Could not load NyayaGuide articles: %s", exc)
        return {}
    if not isinstance(raw, dict):
        logger.error("guides.json must contain an object")
        return {}

    guides: dict[str, GuideArticle] = {}
    for notice_type, item in raw.items():
        if not isinstance(item, dict):
            continue
        try:
            guides[str(notice_type)] = GuideArticle(
                notice_type=str(notice_type),
                title=str(item.get("title") or "Legal guide"),
                overview=str(item.get("overview") or ""),
                steps=tuple(
                    (str(step.get("title", "")), str(step.get("detail", "")))
                    for step in item.get("steps", [])
                    if isinstance(step, dict)
                ),
                documents=tuple(str(doc) for doc in item.get("documents", [])),
                timeline=tuple(
                    (str(point.get("when", "")), str(point.get("action", "")))
                    for point in item.get("timeline", [])
                    if isinstance(point, dict)
                ),
                mistakes=tuple(str(value) for value in item.get("mistakes", [])),
                lawyer_flags=tuple(str(value) for value in item.get("lawyer_flags", [])),
                reply_points=tuple(str(value) for value in item.get("reply_points", [])),
            )
        except Exception as exc:  # pragma: no cover - validation guard
            logger.warning("Skipping malformed guide %s: %s", notice_type, exc)
    return guides


def _fallback_guide(notice_type: str) -> GuideArticle:
    return GuideArticle(
        notice_type=notice_type,
        title="A legal notice: first steps",
        overview=(
            "A legal notice is a formal written demand sent before a case is filed. "
            "Read it carefully, note the deadline, and reply in writing."
        ),
        steps=(
            (
                "Identify the sender and the demand",
                "Write down who sent the notice, what they want, and the date.",
            ),
            (
                "Reply in writing",
                "Send a polite reply by registered post and keep proof of delivery.",
            ),
            (
                "Get free legal help",
                "Call the NALSA helpline 15100 or contact your District Legal Services Authority.",
            ),
        ),
        documents=("The notice", "The agreement or receipt referred to", "Proof of payment"),
        timeline=(("Immediately", "Note the sender, demand, and deadline."),),
        mistakes=("Ignoring the notice.", "Replying only by phone."),
        lawyer_flags=("The notice threatens criminal action.", "The amount is unclear."),
        reply_points=("Acknowledge the notice.", "Deny or clarify the claim."),
    )


def get_guide(
    notice_type: str,
    language: str,
    locales: LocaleStore | None = None,
) -> GuideResponse:
    store = locales or get_locale_store()
    code = normalize_language(language)
    guide = _load_guides().get(notice_type) or _fallback_guide(notice_type)
    notice = store.notice(code, notice_type)
    labels = store.labels(code)
    english_notice = store.english_notice(notice_type)

    native_summary = _safe_format(
        str(store.get(code).get("summary_frame", "")),
        {
            "topic": str(notice.get("topic", "")),
            "sender": str(labels.get("sender_unknown", "The sender")),
            "allegation": str(notice.get("allegation", "")),
            "date_clause": str(labels.get("date_clause_none", "")),
            "consequence": str(notice.get("consequence", "")),
        },
    )

    return GuideResponse(
        notice_type=cast(Any, notice_type),
        notice_type_label=str(notice.get("label", english_notice.get("label", "Legal Notice"))),
        title=guide.title,
        overview=guide.overview,
        native_summary=native_summary,
        steps=[
            GuideStep(number=index, title=title, detail=detail)
            for index, (title, detail) in enumerate(guide.steps, start=1)
        ],
        documents=list(guide.documents),
        timeline=[
            GuideTimelineItem(when=when, action=action)
            for when, action in guide.timeline
        ],
        mistakes=list(guide.mistakes),
        lawyer_flags=list(guide.lawyer_flags),
        reply_points=list(guide.reply_points),
        disclaimer=str(labels.get("disclaimer", "")),
        language=cast(Any, code),
    )


@lru_cache(maxsize=1)
def _load_legal_aid() -> LegalAidDirectory:
    path = get_settings().data_dir / "legal_aid.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        logger.error("Could not load legal aid directory: %s", exc)
        return LegalAidDirectory(
            helpline="15100",
            website="https://nalsa.gov.in",
            note="Call the free NALSA helpline 15100 for legal aid.",
            states={},
        )

    states: dict[str, tuple[str, ...]] = {}
    raw_states = raw.get("states", {}) if isinstance(raw, dict) else {}
    if isinstance(raw_states, dict):
        for state, districts in raw_states.items():
            if isinstance(districts, list):
                states[str(state)] = tuple(str(district) for district in districts)
    coordinates: list[LegalAidCoord] = []
    raw_coords = raw.get("coordinates", {}) if isinstance(raw, dict) else {}
    if isinstance(raw_coords, dict):
        for district_name, info in raw_coords.items():
            if not isinstance(info, dict):
                continue
            try:
                coordinates.append(
                    LegalAidCoord(
                        district=str(district_name),
                        state=str(info.get("state") or ""),
                        lat=float(info["lat"]),
                        lon=float(info["lon"]),
                        address=str(info.get("address") or ""),
                        phone=str(info.get("phone") or "15100"),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
    return LegalAidDirectory(
        helpline=str(raw.get("helpline") or "15100"),
        website=str(raw.get("website") or "https://nalsa.gov.in"),
        note=str(raw.get("note") or ""),
        states=states,
        coordinates=tuple(coordinates),
    )


def get_legal_aid_options() -> LegalAidOptionsResponse:
    directory = _load_legal_aid()
    states = [
        StateOption(
            name=state,
            slsa_name=f"{state} State Legal Services Authority",
            districts=[
                DistrictOption(
                    name=district,
                    dlsa_name=f"District Legal Services Authority, {district}",
                )
                for district in districts
            ],
        )
        for state, districts in sorted(directory.states.items())
    ]
    return LegalAidOptionsResponse(
        states=states,
        helpline=directory.helpline,
        website=directory.website,
    )


def _match_state(directory: LegalAidDirectory, state: str) -> str | None:
    target = state.strip().casefold()
    for candidate in directory.states:
        if candidate.casefold() == target:
            return candidate
    return None


def _match_district(districts: tuple[str, ...], district: str) -> str | None:
    target = district.strip().casefold()
    for candidate in districts:
        if candidate.casefold() == target:
            return candidate
    return None


_ELIGIBILITY = (
    "Women and children",
    "Members of Scheduled Castes, Scheduled Tribes, and other disadvantaged groups",
    "Persons with disabilities",
    "Victims of trafficking, disaster, violence, or abuse",
    "Industrial workmen",
    "Persons in custody or detention",
    "Persons whose annual income is below the limit set by the State Legal Services Authority",
    "Any person for whom the court or the Legal Services Authority considers legal aid necessary",
)

_DOCUMENTS = (
    "Aadhaar card, voter ID, or another identity proof",
    "Address proof",
    "Income certificate, ration card, or salary slip",
    "The legal notice, court papers, or complaint",
    "Any agreement, receipt, cheque, or other document connected to the dispute",
)

_APPLICATION_STEPS = (
    "Call 15100 or visit the front office of the District Legal Services Authority (DLSA) in your district court complex.",
    "Ask for Form A, the application for free legal aid, or download it from your State Legal Services Authority website.",
    "Attach your identity, address, income, and case documents. Keep a copy of everything.",
    "Meet the legal aid lawyer assigned to your application and explain the facts and deadline.",
    "Follow up with the DLSA office and keep the acknowledgement of your application.",
)


@lru_cache(maxsize=1)
def _load_backend_i18n() -> dict[str, Any]:
    path = get_settings().data_dir / "i18n_backend.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def find_legal_aid(state: str, district: str, language: str = "en") -> LegalAidResponse:
    directory = _load_legal_aid()
    state_clean = state.strip()[:80] or "Your state"
    district_clean = district.strip()[:80] or "Your district"
    matched_state = _match_state(directory, state_clean)
    matched_district: str | None = None
    if matched_state is not None:
        matched_district = _match_district(
            directory.states[matched_state], district_clean
        )

    resolved_state = matched_state or state_clean
    resolved_district = matched_district or district_clean
    matched = matched_state is not None and matched_district is not None

    if matched:
        note = (
            f"Showing the indicative DLSA entry for {resolved_district}, "
            f"{resolved_state}. {directory.note}"
        )
    elif matched_state is not None:
        note = (
            f"We could not match “{district_clean}” in our demo district list for "
            f"{resolved_state}. Call {directory.helpline} and ask for the DLSA nearest "
            "to you. The application steps below still apply."
        )
    else:
        note = (
            f"We could not match “{state_clean}” in our demo directory. Call "
            f"{directory.helpline} and ask for the District Legal Services Authority "
            "nearest to you. The application steps below still apply."
        )

    coord_match: LegalAidCoord | None = None
    if matched:
        for item in directory.coordinates:
            if (
                item.district.casefold() == resolved_district.casefold()
                and item.state.casefold() == resolved_state.casefold()
            ):
                coord_match = item
                break

    address = (
        coord_match.address
        if coord_match and coord_match.address
        else f"District Court Complex, {resolved_district}, {resolved_state}"
    )
    phone = (
        f"{coord_match.phone} (free national legal aid helpline)"
        if coord_match and coord_match.phone
        else f"{directory.helpline} (free national legal aid helpline)"
    )

    code = normalize_language(language)
    extra = _load_backend_i18n().get("legal_aid", {}).get(code, {})
    dlsa_prefix = str(extra.get("dlsa_prefix") or "District Legal Services Authority,")
    if matched and extra.get("note_matched"):
        note = str(extra["note_matched"]).format(
            district=resolved_district, state=resolved_state
        )
    elif not matched and extra.get("note_unmatched"):
        query_label = district_clean if matched_state is not None else state_clean
        note = str(extra["note_unmatched"]).format(query=query_label)

    hours_text = str(
        extra.get("hours")
        or "Monday to Friday, 10:00 AM to 5:00 PM (confirm local hours before visiting)"
    )
    elig_list = list(extra.get("eligibility") or _ELIGIBILITY)
    doc_list = list(extra.get("documents") or _DOCUMENTS)
    step_list = list(extra.get("steps") or _APPLICATION_STEPS)

    return LegalAidResponse(
        matched=matched,
        state=resolved_state,
        district=resolved_district,
        dlsa_name=f"{dlsa_prefix} {resolved_district}".strip(),
        address=address,
        phone=phone,
        helpline=directory.helpline,
        website=directory.website,
        hours=hours_text,
        note=note,
        eligibility=elig_list,
        documents=doc_list,
        application_steps=step_list,
    )


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    return earth_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def find_nearest_legal_aid(lat: float, lon: float, language: str = "en") -> LegalAidResponse:
    """Return the nearest mapped DLSA office based on WGS-84 coordinates."""
    directory = _load_legal_aid()
    if not directory.coordinates:
        return find_legal_aid("Maharashtra", "Pune", language)

    nearest = min(
        directory.coordinates,
        key=lambda c: _haversine_km(lat, lon, c.lat, c.lon),
    )
    dist_km = _haversine_km(lat, lon, nearest.lat, nearest.lon)
    response = find_legal_aid(nearest.state, nearest.district, language)
    code = normalize_language(language)
    extra = _load_backend_i18n().get("legal_aid", {}).get(code, {})
    if extra.get("note_nearest"):
        note_text = str(extra["note_nearest"]).format(
            district=nearest.district, state=nearest.state, km=f"{dist_km:.1f}"
        )
    else:
        note_text = (
            f"Nearest mapped DLSA: {nearest.district}, {nearest.state} "
            f"(~{dist_km:.1f} km from your location). {directory.note}"
        )
    return response.model_copy(update={"note": note_text})
