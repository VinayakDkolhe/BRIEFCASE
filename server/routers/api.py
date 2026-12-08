"""JSON API for NyayaDost.

Every route is defensive: expected failures raise :class:`AppError` with a
citizen-friendly message, while unexpected failures are logged with the request
ID and converted by the application-level handlers in ``server.main``.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import time
from typing import Any, cast

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from server.config import get_settings
from server.errors import AppError, DocumentError, RateLimitError
from server.models import (
    AnalysisResponse,
    AnalyzeRequest,
    AppLimits,
    AskRequest,
    AskResponse,
    BootstrapResponse,
    DemoTelemetryResponse,
    GuideResponse,
    HealthResponse,
    LanguageOption,
    LegalAidOptionsResponse,
    LegalAidResponse,
    LiveTokenRequest,
    LiveTokenResponse,
    NoticeTypeOption,
    PersonalizedGuideRequest,
    PersonalizedGuideResponse,
    ReplyCustomizeRequest,
    ReplyCustomizeResponse,
    STTResponse,
    ScamCheckRequest,
    ScamCheckResponse,
    ShareSummaryRequest,
    ShareSummaryResponse,
    StackFeatureStatus,
    TTSRequest,
    TTSResponse,
    TranslateRequest,
    TranslationResponse,
    VisionBlock,
    VisionInspectResponse,
)
from server.services.content import (
    find_legal_aid,
    find_nearest_legal_aid,
    get_guide,
    get_legal_aid_options,
    get_samples,
)
from server.services.document_parser import parse_pdf_bytes, sanitize_filename
from server.services.localization import (
    LANGUAGE_ALIASES,
    NOTICE_IDS,
    get_locale_store,
    normalize_language,
)
from server.services.ratelimit import client_identifier, get_rate_limiter
from server.services.gemini_service import (
    IMAGE_MIME_TYPES,
    LANGUAGE_NAMES,
    get_gemini_service,
)
from server.services.scam_check import check_notice_authenticity
from server.services.share_store import create_share_summary
from server.services.simplifier import analyze_notice, now_ist_iso
from server.services.vision_service import get_cloud_vision_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["api"])

_ALLOWED_PDF_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",
    "binary/octet-stream",
}
_ALLOWED_IMAGE_TYPES = set(IMAGE_MIME_TYPES)


def _enforce_rate_limit(request: Request, category: str, limit: int) -> None:
    settings = get_settings()
    key = f"{category}:{client_identifier(request)}"
    result = get_rate_limiter().check(
        key, limit, settings.rate_limit_window_seconds
    )
    if not result.allowed:
        raise RateLimitError(result.retry_after)


def _resolve_language(raw: str, field: str = "language") -> str:
    cleaned = (raw or "").strip().lower().replace("_", "-")
    if cleaned not in LANGUAGE_ALIASES:
        raise AppError(
            "unsupported_language",
            "That language is not available yet.",
            hint="Choose English, Hindi, Marathi, Gujarati, Tamil, Telugu, or Bengali.",
            status_code=422,
            details={"field": field},
        )
    return normalize_language(cleaned)


# ---------------------------------------------------------------------------
# Bootstrap and health
# ---------------------------------------------------------------------------


@router.get("/bootstrap", response_model=BootstrapResponse)
def bootstrap(language: str = Query(default="en", max_length=20)) -> BootstrapResponse:
    settings = get_settings()
    store = get_locale_store()
    code = _resolve_language(language)
    options: list[NoticeTypeOption] = []
    for notice_id in NOTICE_IDS:
        english = store.english_notice(notice_id)
        localized = store.notice(code, notice_id)
        options.append(
            NoticeTypeOption(
                id=cast(Any, notice_id),
                label=str(localized.get("label", english.get("label", notice_id))),
                label_en=str(english.get("label", notice_id)),
                statute=str(english.get("statute", "")),
                severity=cast(Any, english.get("severity", "warning")),
            )
        )

    return BootstrapResponse(
        version=settings.version,
        mode=cast(Any, settings.mode),
        gemini_configured=settings.gemini_configured,
        languages=[LanguageOption(**language.model_dump()) for language in store.languages],
        notice_types=options,
        samples=get_samples(),
        limits=AppLimits(
            max_upload_mb=settings.max_upload_mb,
            max_text_chars=settings.max_text_chars,
            max_tts_chars=settings.max_tts_chars,
            max_pdf_pages=settings.max_pdf_pages,
        ),
        generated_at=now_ist_iso(),
    )


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    store = get_locale_store()
    return HealthResponse(
        status="ok",
        version=settings.version,
        mode=cast(Any, settings.mode),
        gemini_configured=settings.gemini_configured,
        cloud_vision_configured=settings.cloud_vision_configured,
        locales=sorted(store.locales.keys()),
        time_ist=now_ist_iso(),
    )


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------


def _localize_analysis_response(resp: AnalysisResponse, code: str) -> AnalysisResponse:
    """Ensure non-English fields on an AnalysisResponse are cleanly translated in live mode."""
    if code == "en" or not get_settings().gemini_configured:
        return resp
    svc = get_gemini_service()
    items: list[str] = [
        resp.urgency.label,
        resp.urgency.explanation,
        resp.reply.subject,
        resp.reply.template,
    ]
    translated = svc.translate_strings(items, code)
    new_urgency = resp.urgency.model_copy(
        update={
            "label": translated[0] or resp.urgency.label,
            "explanation": translated[1] or resp.urgency.explanation,
        }
    )
    new_reply = resp.reply.model_copy(
        update={
            "subject": translated[2] or resp.reply.subject,
            "template": translated[3] or resp.reply.template,
        }
    )
    new_warning = resp.warning
    if new_warning:
        new_warning = svc.translate_strings([new_warning], code)[0] or new_warning
    return resp.model_copy(update={"urgency": new_urgency, "reply": new_reply, "warning": new_warning})


@router.post("/analyze", response_model=AnalysisResponse)
def analyze(payload: AnalyzeRequest, request: Request) -> AnalysisResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "analyze", settings.rate_limit_analyze)
    code = _resolve_language(payload.language)
    res = analyze_notice(
        text=payload.text,
        language=payload.language,
        source_name=payload.source_name,
        source_kind="text",
    )
    return _localize_analysis_response(res, code)


@router.post("/analyze/upload", response_model=AnalysisResponse)
async def analyze_upload(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form(default="en"),
) -> AnalysisResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "analyze", settings.rate_limit_analyze)
    code = _resolve_language(language)
    display_name = sanitize_filename(file.filename)

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    is_image = content_type in _ALLOWED_IMAGE_TYPES
    if content_type and content_type not in _ALLOWED_PDF_TYPES and not is_image:
        raise DocumentError(
            "unsupported_file",
            "That file type is not supported for upload.",
            hint="Upload a PDF or a photo of the notice, or paste the notice text in the text tab.",
        )

    try:
        data = await file.read(settings.max_upload_bytes + 1)
    except Exception as exc:
        logger.warning("Could not read uploaded file %s: %s", display_name, exc)
        raise DocumentError(
            "upload_read_failed",
            "We could not read that upload.",
            hint="Try again, or paste the notice text instead.",
        ) from exc
    finally:
        try:
            await file.close()
        except Exception:  # pragma: no cover - defensive cleanup
            pass

    if len(data) > settings.max_upload_bytes:
        raise DocumentError(
            "upload_too_large",
            f"That file is larger than {settings.max_upload_mb} MB.",
            hint="Upload a smaller PDF or photo, or paste only the notice text.",
            status_code=413,
        )

    if is_image:
        extraction = get_gemini_service().analyze_image(data, content_type, code)
        res = analyze_notice(
            text=extraction.text,
            language=code,
            source_name=display_name,
            source_kind="image",
            warnings=[extraction.warning] if extraction.warning else None,
        )
        return _localize_analysis_response(res, code)

    try:
        parsed = parse_pdf_bytes(data, display_name)
    except DocumentError as exc:
        if exc.code == "pdf_scanned" and settings.gemini_configured:
            ocr_pages: list[str] = []
            page_count = 0
            try:
                import pypdfium2 as pdfium  # type: ignore

                pdf = pdfium.PdfDocument(data)
                page_count = len(pdf)
                gemini_svc = get_gemini_service()
                for page_idx in range(min(page_count, 2)):
                    page = pdf[page_idx]
                    bitmap = page.render(scale=2.0)
                    pil_img = bitmap.to_pil()
                    buf = io.BytesIO()
                    pil_img.save(buf, format="PNG")
                    extraction = gemini_svc.analyze_image(buf.getvalue(), "image/png", code)
                    if extraction.text and not extraction.is_mock:
                        ocr_pages.append(extraction.text.strip())
            except Exception as ocr_exc:
                logger.warning("Scanned PDF vision fallback failed: %s", ocr_exc)
            if ocr_pages:
                res = analyze_notice(
                    text="\n\n".join(ocr_pages),
                    language=code,
                    source_name=display_name,
                    source_kind="pdf",
                    pages=page_count or len(ocr_pages),
                    truncated=page_count > 2,
                    warnings=["Scanned PDF read via Gemini Vision."],
                )
                return _localize_analysis_response(res, code)
        raise
    res = analyze_notice(
        text=parsed.text,
        language=code,
        source_name=display_name,
        source_kind="pdf",
        pages=parsed.pages,
        truncated=parsed.truncated,
        warnings=parsed.warnings,
    )
    return _localize_analysis_response(res, code)


@router.post("/analyze/multi-upload", response_model=AnalysisResponse)
async def analyze_multi_upload(
    request: Request,
    files: list[UploadFile] = File(...),
    language: str = Form(default="en"),
) -> AnalysisResponse:
    """Stitch up to 5 photographed pages of one notice into one plain-language brief."""
    settings = get_settings()
    _enforce_rate_limit(request, "analyze", settings.rate_limit_analyze)
    code = _resolve_language(language)

    if not files:
        raise DocumentError(
            "empty_upload",
            "No files were selected.",
            hint="Select 1 to 5 notice photos to stitch together.",
        )
    if len(files) > 5:
        raise DocumentError(
            "too_many_pages",
            "Please upload at most 5 notice pages at once.",
            hint="Combine only the first 5 pages or split into batches.",
        )

    gemini_svc = get_gemini_service()
    page_texts: list[str] = []
    warnings: list[str] = []
    names: list[str] = []

    for idx, upload in enumerate(files, start=1):
        display_name = sanitize_filename(upload.filename)
        content_type = (upload.content_type or "").split(";")[0].strip().lower()
        if content_type not in _ALLOWED_IMAGE_TYPES:
            try:
                await upload.close()
            except Exception:
                pass
            raise DocumentError(
                "unsupported_file",
                f"Page {idx} ({display_name}) is not a supported image format.",
                hint="Upload JPG, PNG, or WebP photos for multi-page stitching.",
            )
        try:
            data = await upload.read(settings.max_upload_bytes + 1)
        finally:
            try:
                await upload.close()
            except Exception:
                pass
        if len(data) > settings.max_upload_bytes:
            raise DocumentError(
                "upload_too_large",
                f"Page {idx} exceeds {settings.max_upload_mb} MB.",
                status_code=413,
            )
        extraction = gemini_svc.analyze_image(data, content_type, code)
        if extraction.warning and extraction.warning not in warnings:
            warnings.append(extraction.warning)
        if extraction.text.strip():
            page_texts.append(f"--- Page {idx} ---\n{extraction.text.strip()}")
        names.append(display_name)

    combined = "\n\n".join(page_texts)
    source_label = f"{names[0]} (+{len(names) - 1} pages)" if len(names) > 1 else names[0]
    res = analyze_notice(
        text=combined,
        language=code,
        source_name=source_label,
        source_kind="image",
        pages=len(files),
        warnings=warnings or None,
    )
    return _localize_analysis_response(res, code)


# ---------------------------------------------------------------------------
# Gemini-backed voice, vision, and translation
# ---------------------------------------------------------------------------


@router.post("/translate", response_model=TranslationResponse)
def translate(payload: TranslateRequest, request: Request) -> TranslationResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    result = get_gemini_service().translate(
        payload.text,
        payload.target_language,
        payload.source_language,
    )
    return TranslationResponse(
        translated_text=result.text,
        source_language=payload.source_language,
        target_language=payload.target_language,
        provider=result.provider,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
        truncated=result.truncated,
    )


@router.post("/tts", response_model=TTSResponse)
def text_to_speech(payload: TTSRequest, request: Request) -> TTSResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    result = get_gemini_service().text_to_speech(
        payload.text,
        payload.language,
        payload.speaker,
        payload.pace,
    )
    transcript = payload.text.strip()
    if len(transcript) > settings.max_tts_chars:
        transcript = transcript[: settings.max_tts_chars].rstrip()
    return TTSResponse(
        audio_base64=base64.b64encode(result.audio).decode("ascii"),
        mime_type=result.mime_type,
        duration_seconds=result.duration_seconds,
        transcript=transcript,
        language=payload.language,
        speaker=(payload.speaker or settings.gemini_tts_voice),
        provider=result.provider,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
    )


@router.post("/stt", response_model=STTResponse)
async def speech_to_text(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form(default="en"),
) -> STTResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    code = _resolve_language(language)
    try:
        audio = await file.read(settings.max_stt_bytes + 1)
    except Exception as exc:
        logger.warning("Could not read uploaded audio: %s", exc)
        raise AppError(
            "audio_read_failed",
            "We could not read that recording.",
            hint="Try recording again, or upload a smaller audio file.",
            status_code=422,
        ) from exc
    finally:
        try:
            await file.close()
        except Exception:  # pragma: no cover - defensive cleanup
            pass

    if len(audio) > settings.max_stt_bytes:
        raise AppError(
            "audio_too_large",
            f"That recording is larger than {settings.max_stt_mb} MB.",
            hint="Record a shorter message, or upload a smaller audio file.",
            status_code=413,
        )

    result = get_gemini_service().speech_to_text(
        audio,
        sanitize_filename(file.filename or "dictation.webm"),
        file.content_type,
        code,
    )
    return STTResponse(
        transcript=result.transcript,
        language_code=result.language_code,
        provider=result.provider,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
    )


# ---------------------------------------------------------------------------
# NyayaGuide and legal aid
# ---------------------------------------------------------------------------


def _localize_guide_response(res: GuideResponse, code: str) -> GuideResponse:
    if code == "en" or not get_settings().gemini_configured:
        return res
    flat: list[str] = [res.title, res.overview]
    for step in res.steps:
        flat.extend([step.title, step.detail])
    n_steps = len(res.steps)
    flat.extend(res.documents)
    n_docs = len(res.documents)
    for item in res.timeline:
        flat.extend([item.when, item.action])
    n_tl = len(res.timeline)
    flat.extend(res.mistakes)
    n_mis = len(res.mistakes)
    flat.extend(res.lawyer_flags)
    n_flg = len(res.lawyer_flags)
    flat.extend(res.reply_points)

    tr = get_gemini_service().translate_strings(flat, code)
    idx = 2
    new_steps = []
    for step in res.steps:
        new_steps.append(step.model_copy(update={"title": tr[idx], "detail": tr[idx + 1]}))
        idx += 2
    new_docs = tr[idx : idx + n_docs]
    idx += n_docs
    new_tl = []
    for item in res.timeline:
        new_tl.append(item.model_copy(update={"when": tr[idx], "action": tr[idx + 1]}))
        idx += 2
    new_mis = tr[idx : idx + n_mis]
    idx += n_mis
    new_flg = tr[idx : idx + n_flg]
    idx += n_flg
    new_rp = tr[idx:]
    return res.model_copy(
        update={
            "title": tr[0],
            "overview": tr[1],
            "steps": new_steps,
            "documents": new_docs,
            "timeline": new_tl,
            "mistakes": new_mis,
            "lawyer_flags": new_flg,
            "reply_points": new_rp,
        }
    )


def _localize_legal_aid_response(res: LegalAidResponse, code: str) -> LegalAidResponse:
    if code == "en" or not get_settings().gemini_configured:
        return res
    flat: list[str] = [res.dlsa_name, res.hours, res.note]
    n_el = len(res.eligibility)
    flat.extend(res.eligibility)
    n_doc = len(res.documents)
    flat.extend(res.documents)
    flat.extend(res.application_steps)
    tr = get_gemini_service().translate_strings(flat, code)
    idx = 3
    new_el = tr[idx : idx + n_el]
    idx += n_el
    new_doc = tr[idx : idx + n_doc]
    idx += n_doc
    new_steps = tr[idx:]
    return res.model_copy(
        update={
            "dlsa_name": tr[0],
            "hours": tr[1],
            "note": tr[2],
            "eligibility": new_el,
            "documents": new_doc,
            "application_steps": new_steps,
        }
    )


@router.get("/guide/{notice_type}", response_model=GuideResponse)
def guide(
    notice_type: str,
    language: str = Query(default="en", max_length=20),
) -> GuideResponse:
    if notice_type not in NOTICE_IDS:
        raise AppError(
            "guide_not_found",
            "That guide is not available.",
            hint="Choose a notice type from the list and try again.",
            status_code=404,
        )
    code = _resolve_language(language)
    return _localize_guide_response(get_guide(notice_type, code), code)


@router.get("/legal-aid/options", response_model=LegalAidOptionsResponse)
def legal_aid_options() -> LegalAidOptionsResponse:
    return get_legal_aid_options()


@router.get("/legal-aid", response_model=LegalAidResponse)
def legal_aid(
    state: str = Query(min_length=2, max_length=80),
    district: str = Query(min_length=2, max_length=80),
    language: str = Query(default="en", max_length=20),
) -> LegalAidResponse:
    code = _resolve_language(language)
    return _localize_legal_aid_response(find_legal_aid(state, district), code)


@router.get("/legal-aid/nearest", response_model=LegalAidResponse)
def legal_aid_nearest(
    lat: float = Query(ge=-90.0, le=90.0),
    lon: float = Query(ge=-180.0, le=180.0),
    language: str = Query(default="en", max_length=20),
) -> LegalAidResponse:
    code = _resolve_language(language)
    return _localize_legal_aid_response(find_nearest_legal_aid(lat, lon), code)


@router.post("/scam-check", response_model=ScamCheckResponse)
def scam_check(payload: ScamCheckRequest, request: Request) -> ScamCheckResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "analyze", settings.rate_limit_analyze)
    code = _resolve_language(payload.language)
    res = check_notice_authenticity(payload.text, code)
    summary = res.summary
    signals = list(res.signals)
    steps = list(res.verification_steps)
    if code != "en" and settings.gemini_configured:
        flat = [summary] + signals + steps
        tr = get_gemini_service().translate_strings(flat, code)
        summary = tr[0]
        n_sig = len(signals)
        signals = tr[1 : 1 + n_sig]
        steps = tr[1 + n_sig :]
    return ScamCheckResponse(
        risk_level=cast(Any, res.risk_level),
        score=res.score,
        signals=signals,
        verification_steps=steps,
        summary=summary,
        provider=res.provider,
        is_mock=res.is_mock,
    )


@router.post("/share/summary", response_model=ShareSummaryResponse)
def share_summary(payload: ShareSummaryRequest, request: Request) -> ShareSummaryResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "analyze", settings.rate_limit_analyze)
    brief = create_share_summary(
        notice_title=payload.notice_title,
        notice_type=payload.notice_type,
        language=payload.language,
        summary_body=payload.summary_body,
        deadline_date=payload.deadline_date,
        urgency_label=payload.urgency_label,
        next_steps=payload.next_steps,
    )
    return ShareSummaryResponse(
        token=brief.token,
        share_url=f"/share/{brief.token}",
        expires_at=brief.expires_at,
    )


# ---------------------------------------------------------------------------
# Suitcase interactive AI: Q&A, Reply Customizer, Vision Inspector, Live, ICS
# ---------------------------------------------------------------------------


@router.post("/ask", response_model=AskResponse)
def ask_notice(payload: AskRequest, request: Request) -> AskResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    result = get_gemini_service().ask_about_notice(
        question=payload.question,
        notice_text=payload.notice_text,
        language=payload.language,
        notice_type=payload.notice_type,
        summary_body=payload.summary_body,
    )
    return AskResponse(
        answer=result.answer,
        suggested_actions=result.suggested_actions,
        language=payload.language,
        provider=result.provider,
        model=result.model,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
        latency_ms=result.latency_ms,
    )


@router.post("/reply/customize", response_model=ReplyCustomizeResponse)
def customize_reply(
    payload: ReplyCustomizeRequest, request: Request
) -> ReplyCustomizeResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    result = get_gemini_service().customize_reply(
        notice_type=payload.notice_type,
        base_template=payload.base_template,
        user_facts=payload.user_facts,
        sender_name=payload.sender_name,
        recipient_name=payload.recipient_name,
        language=payload.language,
    )
    return ReplyCustomizeResponse(
        customized_reply=result.customized_reply,
        language=payload.language,
        provider=result.provider,
        model=result.model,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
        latency_ms=result.latency_ms,
    )


@router.post("/guide/personalized", response_model=PersonalizedGuideResponse)
def personalized_guide(
    payload: PersonalizedGuideRequest, request: Request
) -> PersonalizedGuideResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    result = get_gemini_service().personalized_guide(
        notice_type=payload.notice_type,
        notice_text=payload.notice_text,
        summary_body=payload.summary_body,
        user_profile=payload.user_profile,
        user_situation=payload.user_situation,
        language=payload.language,
    )
    return PersonalizedGuideResponse(
        first_step=result.first_step,
        action_plan=result.action_plan,
        avoid_list=result.avoid_list,
        documents_needed=result.documents_needed,
        language=payload.language,
        provider=result.provider,
        model=result.model,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
        latency_ms=result.latency_ms,
    )


@router.post("/vision/inspect", response_model=VisionInspectResponse)
async def inspect_image_vision(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form(default="en"),
) -> VisionInspectResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "analyze", settings.rate_limit_analyze)
    code = _resolve_language(language)
    content_type = (file.content_type or "image/jpeg").split(";")[0].strip().lower()
    if content_type not in _ALLOWED_IMAGE_TYPES:
        raise DocumentError(
            "unsupported_image",
            "That image format is not supported for vision inspection.",
            hint="Upload a JPEG, PNG, WEBP, HEIC, or HEIF image.",
        )

    try:
        data = await file.read(settings.max_upload_bytes + 1)
    finally:
        try:
            await file.close()
        except Exception:
            pass

    if len(data) > settings.max_upload_bytes:
        raise DocumentError(
            "upload_too_large",
            f"That image is larger than {settings.max_upload_mb} MB.",
            status_code=413,
        )

    started = time.perf_counter()
    gemini_svc = get_gemini_service()
    extracted_text = ""
    gemini_provider = "offline-vision-fallback"
    gemini_model = settings.gemini_vision_model
    gemini_is_mock = True
    warnings: list[str] = []

    try:
        extraction = gemini_svc.analyze_image(data, content_type, code)
        extracted_text = extraction.text
        gemini_provider = extraction.provider
        gemini_model = extraction.model or settings.gemini_vision_model
        gemini_is_mock = extraction.is_mock
        if extraction.warning:
            warnings.append(extraction.warning)
    except AppError as exc:
        warnings.append(exc.message)

    cv_result = get_cloud_vision_service().detect_blocks(data, fallback_text=extracted_text)
    if not extracted_text and cv_result.blocks:
        extracted_text = "\n".join(block.text for block in cv_result.blocks)
    if cv_result.warning:
        warnings.append(cv_result.warning)

    return VisionInspectResponse(
        extracted_text=extracted_text,
        gemini_provider=gemini_provider,
        gemini_model=gemini_model,
        gemini_is_mock=gemini_is_mock,
        cloud_vision_provider=cv_result.provider,
        cloud_vision_is_mock=cv_result.is_mock,
        cloud_vision_configured=cv_result.configured,
        blocks=[
            VisionBlock(
                text=b.text,
                confidence=b.confidence,
                x=b.x,
                y=b.y,
                width=b.width,
                height=b.height,
            )
            for b in cv_result.blocks
        ],
        language_hints=cv_result.language_hints,
        latency_ms=int((time.perf_counter() - started) * 1000),
        warning=" ".join(warnings) if warnings else None,
    )


@router.post("/live/token", response_model=LiveTokenResponse)
def create_live_token(payload: LiveTokenRequest, request: Request) -> LiveTokenResponse:
    settings = get_settings()
    _enforce_rate_limit(request, "voice", settings.rate_limit_voice)
    result = get_gemini_service().create_live_token(
        language=payload.language,
        notice_summary=payload.notice_summary,
    )
    return LiveTokenResponse(
        token=result.token,
        model=result.model,
        expires_at=result.expires_at,
        mode=cast(Any, result.mode),
        is_mock=result.is_mock,
        degraded=result.degraded,
        warning=result.warning,
    )


@router.websocket("/live/ws")
async def live_voice_bridge(websocket: WebSocket) -> None:
    """Interactive Gemini Live companion bridge (server keeps API key private)."""
    await websocket.accept()
    settings = get_settings()
    gemini_svc = get_gemini_service()
    try:
        while True:
            raw_msg = await websocket.receive_text()
            try:
                msg = json.loads(raw_msg)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "message": "Invalid JSON message."})
                continue

            msg_type = str(msg.get("type") or "turn")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            question = str(msg.get("text") or "").strip()
            language = normalize_language(str(msg.get("language") or "en"))
            notice_text = str(msg.get("notice_text") or "")
            notice_type = str(msg.get("notice_type") or "generic")
            summary_body = str(msg.get("summary_body") or "")
            want_audio = bool(msg.get("speak", True))

            if msg_type == "audio":
                audio_in_b64 = str(msg.get("audio_base64") or "").strip()
                audio_mime_in = str(msg.get("mime_type") or "audio/webm")
                if not audio_in_b64:
                    await websocket.send_json({"type": "error", "message": "Empty audio turn."})
                    continue
                try:
                    raw_audio = base64.b64decode(audio_in_b64)
                    stt_res = gemini_svc.speech_to_text(
                        raw_audio,
                        "voice-turn.webm",
                        audio_mime_in,
                        language,
                    )
                    question = stt_res.transcript.strip()
                except Exception as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    continue

            if not question:
                await websocket.send_json({"type": "error", "message": "Please ask a question."})
                continue

            started = time.perf_counter()
            answer_text = ""
            provider = "offline-rulebook-qa"
            model_used = settings.gemini_live_model
            is_mock = True
            degraded = False
            warning: str | None = None

            # Try Gemini Live session first when configured
            live_client = gemini_svc.create_live_client()
            if live_client is not None:
                try:
                    lang_name = LANGUAGE_NAMES.get(language, "English")
                    system_instruction = (
                        f"You are BRIEFCASE, a calm Indian legal-awareness voice assistant speaking {lang_name}. "
                        "Answer in 2-4 crisp sentences grounded only in the notice below. "
                        "Never invent dates or amounts; recommend DLSA helpline 15100 for free legal aid.\n"
                        f"Notice summary: {summary_body[:1000]}\n"
                        f"Notice excerpt: {notice_text[:3000]}"
                    )
                    async with live_client.aio.live.connect(
                        model=settings.gemini_live_model,
                        config={
                            "response_modalities": ["TEXT"],
                            "system_instruction": system_instruction,
                        },
                    ) as session:
                        await session.send(input=question, end_of_turn=True)
                        chunks: list[str] = []
                        async for event in session.receive():
                            text_piece = getattr(event, "text", None)
                            if text_piece:
                                chunks.append(str(text_piece))
                            server_content = getattr(event, "server_content", None)
                            if server_content and getattr(server_content, "turn_complete", False):
                                break
                        joined = "".join(chunks).strip()
                        if joined:
                            answer_text = joined
                            provider = "gemini-live"
                            model_used = settings.gemini_live_model
                            is_mock = False
                except Exception as exc:
                    logger.warning("Gemini Live session fallback triggered: %s", exc)
                    degraded = True

            # Fall back to grounded Gemini Q&A (or deterministic rulebook Q&A)
            if not answer_text:
                qa = gemini_svc.ask_about_notice(
                    question=question,
                    notice_text=notice_text or "Legal notice inquiry",
                    language=language,
                    notice_type=notice_type,
                    summary_body=summary_body,
                )
                answer_text = qa.answer
                provider = qa.provider
                model_used = qa.model
                is_mock = qa.is_mock
                degraded = degraded or qa.degraded
                warning = qa.warning

            audio_b64 = ""
            audio_mime = "audio/wav"
            audio_is_mock = True
            audio_provider = "none"
            if want_audio and answer_text:
                speech = gemini_svc.text_to_speech(answer_text[:600], language)
                audio_b64 = base64.b64encode(speech.audio).decode("ascii")
                audio_mime = speech.mime_type
                audio_is_mock = speech.is_mock
                audio_provider = speech.provider

            await websocket.send_json(
                {
                    "type": "reply",
                    "transcript": question,
                    "text": answer_text,
                    "provider": provider,
                    "model": model_used,
                    "is_mock": is_mock,
                    "degraded": degraded,
                    "warning": warning,
                    "audio_base64": audio_b64,
                    "audio_mime_type": audio_mime,
                    "audio_is_mock": audio_is_mock,
                    "audio_provider": audio_provider,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                }
            )
    except WebSocketDisconnect:
        return


@router.get("/calendar/ics")
def download_calendar_ics(
    title: str = Query(min_length=2, max_length=120),
    date_iso: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
    details: str = Query(default="", max_length=600),
) -> Response:
    """Download an .ics reminder file for Google Calendar / Apple Calendar."""
    compact_date = date_iso.replace("-", "")
    safe_title = re.sub(r"[\r\n]+", " ", title).strip()
    safe_details = re.sub(r"[\r\n]+", " ", details).strip()
    ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Suitcase Legal Aid//GDG Pune//EN\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:suitcase-{compact_date}@nyayadost.local\r\n"
        f"DTSTART;VALUE=DATE:{compact_date}\r\n"
        f"DTEND;VALUE=DATE:{compact_date}\r\n"
        f"SUMMARY:{safe_title}\r\n"
        f"DESCRIPTION:{safe_details} (Free NALSA Legal Aid Helpline: 15100)\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", safe_title[:40] or "deadline") + ".ics"
    return Response(
        content=ics,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/demo/telemetry", response_model=DemoTelemetryResponse)
def demo_telemetry() -> DemoTelemetryResponse:
    settings = get_settings()
    gem = settings.gemini_configured
    cv = settings.cloud_vision_configured
    features = [
        StackFeatureStatus(
            id="gemini-vision",
            name="Multimodal Document Vision",
            product="Gemini Vision",
            model=settings.gemini_vision_model,
            configured=gem,
            mode="live" if gem else "offline-fallback",
            description="Reads photographed notices in English, Marathi, Hindi, Gujarati, Tamil, Telugu, and Bengali.",
        ),
        StackFeatureStatus(
            id="cloud-vision",
            name="OCR Bounding-Box Inspector",
            product="Google Cloud Vision",
            model="DOCUMENT_TEXT_DETECTION",
            configured=cv,
            mode="live" if cv else "offline-fallback",
            description="Detects paragraph bounding boxes and OCR confidence overlays on scanned notices.",
        ),
        StackFeatureStatus(
            id="gemini-reasoning",
            name="Vernacular Simplification & Q&A",
            product="Gemini Interactions API",
            model=settings.gemini_model,
            configured=gem,
            mode="live" if gem else "offline-fallback",
            description="Translates, answers grounded citizen follow-up questions, and customizes reply drafts.",
        ),
        StackFeatureStatus(
            id="gemini-tts",
            name="Accessible Voice Playback",
            product="Gemini TTS",
            model=settings.gemini_tts_model,
            configured=gem,
            mode="live" if gem else "offline-fallback",
            description="Reads explanations aloud in Indian languages for low-literacy and accessibility.",
        ),
        StackFeatureStatus(
            id="gemini-stt",
            name="Voice Dictation",
            product="Gemini Transcribe",
            model=settings.gemini_stt_model,
            configured=gem,
            mode="live" if gem else "offline-fallback",
            description="Converts spoken notice summaries or questions into text.",
        ),
        StackFeatureStatus(
            id="gemini-live",
            name="Real-Time Voice Companion",
            product="Gemini Live + Ephemeral Tokens",
            model=settings.gemini_live_model,
            configured=gem,
            mode="live" if gem else "offline-fallback",
            description="Interactive conversational guidance with server-minted ephemeral tokens and WebSocket bridge.",
        ),
    ]
    return DemoTelemetryResponse(
        app_name="BRIEFCASE",
        version=settings.version,
        mode=cast(Any, settings.mode),
        gemini_configured=gem,
        cloud_vision_configured=cv,
        features=features,
        time_ist=now_ist_iso(),
    )
