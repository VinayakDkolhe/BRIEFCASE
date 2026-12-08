"""Strict request and response contracts for the NyayaDost API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LanguageCode = Literal["en", "hi", "mr", "gu", "ta", "te", "bn"]
NoticeTypeId = Literal[
    "cheque_bounce",
    "rent_eviction",
    "loan_recovery",
    "consumer",
    "maintenance",
    "property",
    "employment",
    "tax",
    "traffic_challan",
    "municipal_civic",
    "cyber_dispute",
    "generic",
]
Severity = Literal["critical", "warning", "normal"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Shared response pieces
# ---------------------------------------------------------------------------


class LanguageOption(BaseModel):
    code: LanguageCode
    english_name: str
    native_name: str
    tts_lang: str


class NoticeTypeOption(BaseModel):
    id: NoticeTypeId
    label: str
    label_en: str
    statute: str
    severity: Severity


class SampleNotice(BaseModel):
    id: str
    title: str
    description: str
    notice_type: NoticeTypeId
    text: str


class SourceInfo(BaseModel):
    name: str
    kind: Literal["pdf", "text", "image"]
    pages: int | None = None
    characters: int
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)


class Fact(BaseModel):
    label: str
    value: str


class Deadline(BaseModel):
    label: str
    date: str = Field(description="ISO date, YYYY-MM-DD")
    date_display: str = Field(description="Indian format DD/MM/YYYY")
    days_remaining: int
    source: Literal["stated", "estimated", "statutory"]
    source_label: str
    severity: Severity
    note: str | None = None


class Step(BaseModel):
    id: str
    title: str
    detail: str
    priority: int


class GlossaryItem(BaseModel):
    key: str
    term: str
    meaning: str


class ReplyDraft(BaseModel):
    note: str
    subject: str
    template: str


class AnalysisResponse(BaseModel):
    analysis_id: str
    notice_type: NoticeTypeId
    notice_type_label: str
    notice_type_label_en: str
    statute: str
    confidence: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)
    language: LanguageCode
    mode: Literal["offline", "live", "hybrid"]
    provider: str
    degraded: bool = False
    warning: str | None = None
    source: SourceInfo
    original_text: str
    summary_title: str
    summary_body: str
    facts: list[Fact]
    deadlines: list[Deadline]
    steps: list[Step]
    glossary: list[GlossaryItem]
    reply: ReplyDraft
    labels: dict[str, str]
    tts_text: str
    disclaimer: str
    generated_at: str


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class AnalyzeRequest(StrictModel):
    text: str = Field(min_length=30, max_length=50000)
    language: LanguageCode = "en"
    source_name: str = Field(default="Pasted notice", max_length=200)

    @field_validator("text")
    @classmethod
    def text_must_have_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The notice text is empty")
        return value


class TranslateRequest(StrictModel):
    text: str = Field(min_length=2, max_length=5000)
    target_language: LanguageCode
    source_language: Literal[
        "auto", "en-IN", "hi-IN", "mr-IN", "gu-IN", "ta-IN", "te-IN", "bn-IN"
    ] = "en-IN"


class TTSRequest(StrictModel):
    text: str = Field(min_length=2, max_length=2500)
    language: LanguageCode
    speaker: str | None = Field(default=None, max_length=40)
    pace: float = Field(default=1.0, ge=0.5, le=2.0)


class TranslationResponse(BaseModel):
    translated_text: str
    source_language: str
    target_language: str
    provider: str
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    truncated: bool = False


class TTSResponse(BaseModel):
    audio_base64: str
    mime_type: str
    duration_seconds: float
    transcript: str
    language: str
    speaker: str
    provider: str
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None


class STTResponse(BaseModel):
    transcript: str
    language_code: str
    provider: str
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None


# ---------------------------------------------------------------------------
# Bootstrap / health
# ---------------------------------------------------------------------------


class AppLimits(BaseModel):
    max_upload_mb: int
    max_text_chars: int
    max_tts_chars: int
    max_pdf_pages: int


class BootstrapResponse(BaseModel):
    version: str
    mode: Literal["live", "offline-demo"]
    gemini_configured: bool
    languages: list[LanguageOption]
    notice_types: list[NoticeTypeOption]
    samples: list[SampleNotice]
    limits: AppLimits
    generated_at: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    mode: Literal["live", "offline-demo"]
    gemini_configured: bool
    cloud_vision_configured: bool = False
    locales: list[str]
    time_ist: str


# ---------------------------------------------------------------------------
# Suitcase interactive AI extensions (Q&A, Reply Customizer, Vision, Live)
# ---------------------------------------------------------------------------


class AskRequest(StrictModel):
    question: str = Field(min_length=3, max_length=1000)
    notice_text: str = Field(min_length=10, max_length=50000)
    language: LanguageCode = "en"
    notice_type: NoticeTypeId = "generic"
    summary_body: str = Field(default="", max_length=5000)


class AskResponse(BaseModel):
    answer: str
    suggested_actions: list[str] = Field(default_factory=list)
    language: LanguageCode
    provider: str
    model: str
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


class ReplyCustomizeRequest(StrictModel):
    notice_type: NoticeTypeId = "generic"
    base_template: str = Field(min_length=10, max_length=12000)
    user_facts: str = Field(min_length=3, max_length=2000)
    sender_name: str = Field(default="", max_length=200)
    recipient_name: str = Field(default="", max_length=200)
    language: LanguageCode = "en"


class ReplyCustomizeResponse(BaseModel):
    customized_reply: str
    language: LanguageCode
    provider: str
    model: str
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


class VisionBlock(BaseModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(ge=0.0, le=1.0)
    height: float = Field(ge=0.0, le=1.0)


class VisionInspectResponse(BaseModel):
    extracted_text: str
    gemini_provider: str
    gemini_model: str
    gemini_is_mock: bool
    cloud_vision_provider: str
    cloud_vision_is_mock: bool
    cloud_vision_configured: bool
    blocks: list[VisionBlock] = Field(default_factory=list)
    language_hints: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    warning: str | None = None


class LiveTokenRequest(StrictModel):
    language: LanguageCode = "en"
    notice_summary: str = Field(default="", max_length=4000)


class LiveTokenResponse(BaseModel):
    token: str | None = None
    model: str
    expires_at: str | None = None
    ws_bridge_path: str = "/api/live/ws"
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None


class StackFeatureStatus(BaseModel):
    id: str
    name: str
    product: str
    model: str
    configured: bool
    mode: Literal["live", "offline-fallback"]
    description: str


class DemoTelemetryResponse(BaseModel):
    app_name: str
    version: str
    mode: Literal["live", "offline-demo"]
    gemini_configured: bool
    cloud_vision_configured: bool
    features: list[StackFeatureStatus]
    time_ist: str


class PersonalizedGuideRequest(StrictModel):
    notice_type: NoticeTypeId = "generic"
    notice_text: str = Field(min_length=10, max_length=50000)
    summary_body: str = Field(default="", max_length=5000)
    user_profile: str = Field(default="senior_citizen", max_length=80)
    user_situation: str = Field(default="", max_length=1500)
    language: LanguageCode = "en"


class PersonalizedGuideResponse(BaseModel):
    first_step: str
    action_plan: list[str]
    avoid_list: list[str]
    documents_needed: list[str]
    language: LanguageCode
    provider: str
    model: str
    mode: Literal["offline", "live"]
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


# ---------------------------------------------------------------------------
# NyayaGuide
# ---------------------------------------------------------------------------


class GuideStep(BaseModel):
    number: int
    title: str
    detail: str


class GuideTimelineItem(BaseModel):
    when: str
    action: str


class GuideResponse(BaseModel):
    notice_type: NoticeTypeId
    notice_type_label: str
    title: str
    overview: str
    native_summary: str
    steps: list[GuideStep]
    documents: list[str]
    timeline: list[GuideTimelineItem]
    mistakes: list[str]
    lawyer_flags: list[str]
    reply_points: list[str]
    disclaimer: str
    language: LanguageCode


# ---------------------------------------------------------------------------
# Legal Aid Finder
# ---------------------------------------------------------------------------


class DistrictOption(BaseModel):
    name: str
    dlsa_name: str


class StateOption(BaseModel):
    name: str
    slsa_name: str
    districts: list[DistrictOption]


class LegalAidOptionsResponse(BaseModel):
    states: list[StateOption]
    helpline: str
    website: str


class LegalAidResponse(BaseModel):
    matched: bool
    state: str
    district: str
    dlsa_name: str
    address: str
    phone: str
    helpline: str
    website: str
    hours: str
    note: str
    eligibility: list[str]
    documents: list[str]
    application_steps: list[str]


# ---------------------------------------------------------------------------
# Accounts and phone OTP
# ---------------------------------------------------------------------------


class OtpRequest(StrictModel):
    phone: str = Field(min_length=10, max_length=20)


class OtpVerifyRequest(StrictModel):
    phone: str = Field(min_length=10, max_length=20)
    code: str = Field(min_length=4, max_length=8)


class UserResponse(BaseModel):
    id: str
    phone: str
    language: str
    created_at: str


class OtpRequestResponse(BaseModel):
    sent: bool
    phone: str
    expires_in_seconds: int
    provider: str
    dev_code: str | None = None


class AuthMeResponse(BaseModel):
    user: UserResponse | None = None


class AuthLoginResponse(BaseModel):
    user: UserResponse


# ---------------------------------------------------------------------------
# Cases, documents, deadlines
# ---------------------------------------------------------------------------


class CaseTextRequest(StrictModel):
    text: str = Field(min_length=30, max_length=50000)
    language: LanguageCode = "en"
    source_name: str = Field(default="Pasted notice", max_length=200)


class CaseUpdateRequest(StrictModel):
    title: str | None = Field(default=None, max_length=120)
    status: Literal["open", "closed", "archived"] | None = None


class DeadlineUpdateRequest(StrictModel):
    status: Literal["pending", "done", "dismissed"]


class CaseDocumentResponse(BaseModel):
    id: str
    filename: str
    mime_type: str
    size_bytes: int
    status: str
    page_count: int | None = None
    created_at: str
    error: str | None = None


class CaseDeadlineResponse(BaseModel):
    id: str
    label: str
    due_date: str
    days_remaining: int
    source: str
    severity: str
    status: str
    note: str | None = None


class CaseReminderResponse(BaseModel):
    id: str
    deadline_id: str
    offset_days: int
    channel: str
    status: str
    sent_at: str | None = None


class CaseSummary(BaseModel):
    id: str
    title: str
    notice_type: str
    language: str
    status: str
    next_deadline: str | None = None
    preview: str = ""
    created_at: str
    updated_at: str
    processing: bool = False


class CaseListResponse(BaseModel):
    cases: list[CaseSummary]


class CaseDetailResponse(CaseSummary):
    analysis: dict[str, Any] | None = None
    documents: list[CaseDocumentResponse] = Field(default_factory=list)
    deadlines: list[CaseDeadlineResponse] = Field(default_factory=list)
    reminders: list[CaseReminderResponse] = Field(default_factory=list)


class DeleteResponse(BaseModel):
    ok: Literal[True] = True
    purge_after: str
    message: str


# ---------------------------------------------------------------------------
# Background jobs
# ---------------------------------------------------------------------------


class TTSJobRequest(StrictModel):
    text: str = Field(min_length=2, max_length=2500)
    language: LanguageCode
    speaker: str | None = Field(default=None, max_length=40)


class JobResponse(BaseModel):
    id: str
    kind: str
    status: Literal["queued", "running", "done", "failed"]
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    code: str
    message: str
    hint: str | None = None
    request_id: str | None = None
    details: dict[str, str | int | float | bool | None] | None = None


class ErrorResponse(BaseModel):
    ok: Literal[False] = False
    error: ErrorDetail


class ScamCheckRequest(StrictModel):
    text: str = Field(min_length=5, max_length=30000)
    language: LanguageCode = "en"


class ScamCheckResponse(BaseModel):
    risk_level: Literal["low", "caution", "high_scam_risk"]
    score: float
    signals: list[str]
    verification_steps: list[str]
    summary: str
    provider: str
    is_mock: bool = False


class ShareSummaryRequest(StrictModel):
    notice_title: str = Field(min_length=2, max_length=160)
    notice_type: str = Field(default="generic", max_length=60)
    language: LanguageCode = "en"
    summary_body: str = Field(min_length=5, max_length=4000)
    deadline_date: str | None = Field(default=None, max_length=40)
    urgency_label: str = Field(default="", max_length=80)
    next_steps: list[str] = Field(default_factory=list, max_length=8)


class ShareSummaryResponse(BaseModel):
    token: str
    share_url: str
    expires_at: str
