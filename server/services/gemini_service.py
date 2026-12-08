"""Gemini integration with honest, functional offline fallbacks.

Live calls used when ``GEMINI_API_KEY`` is present:

  * ``gemini-4-hydrogen``        vision reading + translation
  * ``gemini-3.8-flash-tts``     text-to-speech
  * ``gemini-3.5-transcribe``    speech-to-text

If the key is missing, the SDK is not installed, or a live call fails, the
service returns a deterministic fallback instead of raising. Every API response
says whether the content is live or a demo, so the interface never presents mock
audio or a phrasebook as real Gemini output.
"""

from __future__ import annotations

import base64
import io
import logging
import math
import re
import time
import wave
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from server.config import Settings, get_settings
from server.errors import AppError
from server.services.audio import generate_demo_wav
from server.services.localization import LocaleStore, get_locale_store, normalize_language

logger = logging.getLogger(__name__)

# The app speaks seven languages; Gemini uses BCP-47 tags for speech.
GEMINI_LANGUAGE_CODES: dict[str, str] = {
    "en": "en-IN",
    "hi": "hi-IN",
    "mr": "mr-IN",
    "gu": "gu-IN",
    "ta": "ta-IN",
    "te": "te-IN",
    "bn": "bn-IN",
}

LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "hi": "Hindi",
    "mr": "Marathi",
    "gu": "Gujarati",
    "ta": "Tamil",
    "te": "Telugu",
    "bn": "Bengali",
}

# Gemini TTS ships a fixed catalog of named voices. These are neutral,
# clear voices that read Indian-language text well.
GEMINI_TTS_VOICES = frozenset(
    {
        "Kore", "Puck", "Charon", "Fenrir", "Leda", "Orus", "Aoede",
        "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel",
        "Algieba", "Despina", "Erinome", "Algenib", "Rasalgethi",
        "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux",
        "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix",
        "Sadachbia", "Sadaltager", "Sulafat", "Zephyr",
    }
)
DEFAULT_VOICE = "Kore"

MOCK_PHRASES: dict[str, dict[str, str]] = {
    "hi": {
        "legal notice": "कानूनी नोटिस",
        "notice": "नोटिस",
        "cheque": "चेक",
        "bank": "बैंक",
        "payment": "भुगतान",
        "reply": "उत्तर",
        "deadline": "समय-सीमा",
        "court": "अदालत",
        "advocate": "वकील",
        "amount": "राशि",
        "tenant": "किरायेदार",
        "landlord": "मकान मालिक",
        "loan": "ऋण",
        "consumer": "उपभोक्ता",
        "maintenance": "भरण-पोषण",
        "property": "संपत्ति",
        "salary": "वेतन",
        "tax": "कर",
        "agreement": "समझौता",
        "receipt": "रसीद",
    },
    "mr": {
        "legal notice": "कायदेशीर नोटिस",
        "notice": "नोटिस",
        "cheque": "धनादेश",
        "bank": "बँक",
        "payment": "भुगतान",
        "reply": "उत्तर",
        "deadline": "मुदत",
        "court": "न्यायालय",
        "advocate": "वकील",
        "amount": "रक्कम",
        "tenant": "भाडेकरू",
        "landlord": "घरमालक",
        "loan": "कर्ज",
        "consumer": "ग्राहक",
        "maintenance": "पोटगी",
        "property": "मालमत्ता",
        "salary": "पगार",
        "tax": "कर",
        "agreement": "करार",
        "receipt": "पावती",
    },
    "gu": {
        "legal notice": "કાનૂની નોટિસ",
        "notice": "નોટિસ",
        "cheque": "ચેક",
        "bank": "બેંક",
        "payment": "ચુકવણી",
        "reply": "જવાબ",
        "deadline": "સમયમર્યાદા",
        "court": "અદાલત",
        "advocate": "વકીલ",
        "amount": "રકમ",
        "tenant": "ભાડૂત",
        "landlord": "મકાનમાલિક",
        "loan": "લોન",
        "consumer": "ગ્રાહક",
        "maintenance": "ભરણપોષણ",
        "property": "મિલકત",
        "salary": "પગાર",
        "tax": "કર",
        "agreement": "કરાર",
        "receipt": "રસીદ",
    },
    "ta": {
        "legal notice": "சட்ட நோட்டீஸ்",
        "notice": "நோட்டீஸ்",
        "cheque": "காசோலை",
        "bank": "வங்கி",
        "payment": "பணம் செலுத்துதல்",
        "reply": "பதில்",
        "deadline": "காலக்கெடு",
        "court": "நீதிமன்றம்",
        "advocate": "வழக்கறிஞர்",
        "amount": "தொகை",
        "tenant": "வாடகைதாரர்",
        "landlord": "வீட்டு உரிமையாளர்",
        "loan": "கடன்",
        "consumer": "நுகர்வோர்",
        "maintenance": "ஜீவனாம்சம்",
        "property": "சொத்து",
        "salary": "சம்பளம்",
        "tax": "வரி",
        "agreement": "ஒப்பந்தம்",
        "receipt": "ரசீது",
    },
    "te": {
        "legal notice": "చట్టపరమైన నోటీసు",
        "notice": "నోటీసు",
        "cheque": "చెక్",
        "bank": "బ్యాంకు",
        "payment": "చెల్లింపు",
        "reply": "ప్రత్యుత్తరం",
        "deadline": "గడువు",
        "court": "కోర్టు",
        "advocate": "న్యాయవాది",
        "amount": "మొత్తం",
        "tenant": "అద్దెదారు",
        "landlord": "యజమాని",
        "loan": "రుణం",
        "consumer": "వినియోగదారు",
        "maintenance": "భరణం",
        "property": "ఆస్తి",
        "salary": "జీతం",
        "tax": "పన్ను",
        "agreement": "ఒప్పందం",
        "receipt": "రసీదు",
    },
    "bn": {
        "legal notice": "আইনি নোটিশ",
        "notice": "নোটিশ",
        "cheque": "চেক",
        "bank": "ব্যাংক",
        "payment": "পেমেন্ট",
        "reply": "উত্তর",
        "deadline": "সময়সীমা",
        "court": "আদালত",
        "advocate": "আইনজীবী",
        "amount": "টাকা",
        "tenant": "ভাড়াটিয়া",
        "landlord": "বাড়িওয়ালা",
        "loan": "ঋণ",
        "consumer": "ভোক্তা",
        "maintenance": "ভরণপোষণ",
        "property": "সম্পত্তি",
        "salary": "বেতন",
        "tax": "কর",
        "agreement": "চুক্তি",
        "receipt": "রসিদ",
    },
    "en": {},
}

IMAGE_MIME_TYPES = frozenset(
    {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
)
AUDIO_MIME_TYPES = frozenset(
    {
        "audio/webm",
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/m4a",
        "audio/ogg",
        "audio/aac",
        "audio/flac",
        "application/octet-stream",
    }
)

_NO_TEXT_MARKER = "NO_TEXT_FOUND"


@dataclass(frozen=True, slots=True)
class TranslationResult:
    text: str
    provider: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class SpeechResult:
    audio: bytes
    mime_type: str
    duration_seconds: float
    provider: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None


@dataclass(frozen=True, slots=True)
class TranscriptResult:
    transcript: str
    language_code: str
    provider: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    """Text lifted off a photographed document by Gemini Vision."""

    text: str
    provider: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    model: str = ""
    latency_ms: int = 0


@dataclass(frozen=True, slots=True)
class AskResult:
    answer: str
    suggested_actions: list[str]
    provider: str
    model: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


@dataclass(frozen=True, slots=True)
class ReplyCustomizeResult:
    customized_reply: str
    provider: str
    model: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


@dataclass(frozen=True, slots=True)
class LiveTokenResult:
    token: str | None
    model: str
    expires_at: str | None
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None


@dataclass(frozen=True, slots=True)
class PersonalizedGuideResult:
    first_step: str
    action_plan: list[str]
    avoid_list: list[str]
    documents_needed: list[str]
    provider: str
    model: str
    mode: str
    is_mock: bool
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


class GeminiService:
    def __init__(
        self,
        settings: Settings | None = None,
        locales: LocaleStore | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.locales = locales or get_locale_store()
        self._client: Any | None = None
        self._client_failed = False
        self._model_cooldowns: dict[str, float] = {}
        self._cooldown_seconds = 300.0
        self._translate_cache: OrderedDict[tuple[str, str, str], tuple[float, TranslationResult]] = OrderedDict()
        self._tts_cache: OrderedDict[tuple[str, str, str, float], tuple[float, SpeechResult]] = OrderedDict()
        self._batch_cache: OrderedDict[tuple[tuple[str, ...], str], tuple[float, list[str]]] = OrderedDict()
        self._cache_ttl = 3600.0
        self._cache_max = 128

    @staticmethod
    def _cache_get(cache: OrderedDict[Any, tuple[float, Any]], key: Any, ttl: float) -> Any | None:
        entry = cache.get(key)
        if entry is None:
            return None
        expires_at, val = entry
        if time.monotonic() > expires_at:
            cache.pop(key, None)
            return None
        cache.move_to_end(key)
        return val

    def _cache_set(self, cache: OrderedDict[Any, tuple[float, Any]], key: Any, val: Any) -> None:
        cache[key] = (time.monotonic() + self._cache_ttl, val)
        cache.move_to_end(key)
        while len(cache) > self._cache_max:
            cache.popitem(last=False)

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------

    def translate(
        self,
        text: str,
        target_language: str,
        source_language: str = "en-IN",
    ) -> TranslationResult:
        target = normalize_language(target_language)
        cleaned = text.strip()
        if not cleaned:
            return TranslationResult(
                text="",
                provider="none",
                mode="offline",
                is_mock=False,
                warning="There was no text to translate.",
            )

        limit = self.settings.max_translate_chars
        truncated = len(cleaned) > limit
        if truncated:
            cleaned = cleaned[:limit].rstrip()

        if target == "en":
            return TranslationResult(
                text=cleaned,
                provider="passthrough",
                mode="live" if self.settings.gemini_configured else "offline",
                is_mock=False,
                truncated=truncated,
            )

        cache_key = (cleaned, target, source_language)
        cached = self._cache_get(self._translate_cache, cache_key, self._cache_ttl)
        if cached is not None:
            return cached

        client = self._client_or_none()
        if client is None:
            return self._mock_translate(cleaned, target, truncated, degraded=False)

        try:
            prompt = (
                f"Translate the following text into {LANGUAGE_NAMES.get(target, 'English')}. "
                "Keep every number, date, amount and proper noun exactly as written. "
                "Keep the legal meaning; do not soften or add advice. "
                "Return only the translation, with no notes, labels or quotation marks.\n\n"
                f"{cleaned}"
            )
            interaction = self._create(
                client,
                model=self.settings.gemini_model,
                input=prompt,
            )
            translated = (interaction.output_text or "").strip()
            if not translated:
                raise ValueError("Gemini returned no translated text")
            result = TranslationResult(
                text=translated,
                provider="gemini",
                mode="live",
                is_mock=False,
                truncated=truncated,
            )
            self._cache_set(self._translate_cache, cache_key, result)
            return result
        except Exception as exc:
            logger.warning("Gemini translation failed, using fallback: %s", exc)
            return self._mock_translate(
                cleaned,
                target,
                truncated,
                degraded=True,
                reason="Gemini translation could not be reached",
            )

    def translate_strings(
        self,
        items: list[str],
        target_language: str,
    ) -> list[str]:
        """Batch-translate short UI/guide/legal-aid strings into target_language with 1h LRU cache."""
        target = normalize_language(target_language)
        if not items or target == "en":
            return list(items)

        cleaned = [str(item or "") for item in items]
        key = (tuple(cleaned), target)
        cached = self._cache_get(self._batch_cache, key, self._cache_ttl)
        if cached is not None:
            return list(cached)

        client = self._client_or_none()
        if client is None:
            return list(items)

        lang_name = LANGUAGE_NAMES.get(target, "English")
        try:
            import json as _json

            prompt = (
                f"Translate every string in this JSON array into strictly natural, clear {lang_name} ({target}) script ONLY.\n"
                "Rules:\n"
                "- Do NOT mix English sentences unless an official proper noun, URL, helpline '15100'/'1930', or INR amount requires it.\n"
                "- Preserve numbers, dates, URLs, and [bracketed] placeholders accurately.\n"
                "- Return ONLY a valid JSON array of the EXACT same length and order as the input array.\n\n"
                + _json.dumps(cleaned, ensure_ascii=False)
            )
            interaction = self._create(
                client,
                model=self.settings.gemini_model,
                input=prompt,
            )
            raw = (interaction.output_text or "").strip()
            raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
            parsed = _json.loads(raw)
            if isinstance(parsed, list) and len(parsed) == len(cleaned):
                translated = [str(val).strip() or cleaned[idx] for idx, val in enumerate(parsed)]
                self._cache_set(self._batch_cache, key, translated)
                return list(translated)
        except Exception as exc:
            logger.warning("Batch string translation failed for %s: %s", target, exc)
        return list(items)

    def text_to_speech(
        self,
        text: str,
        language: str,
        speaker: str | None = None,
        pace: float = 1.0,
    ) -> SpeechResult:
        target = normalize_language(language)
        cleaned = text.strip()
        if not cleaned:
            cleaned = self.locales.labels(target).get("audio", "Listen to this explanation")

        limit = self.settings.max_tts_chars
        truncated = len(cleaned) > limit
        if truncated:
            cleaned = self._cut_at_sentence(cleaned, limit)

        voice = self._resolve_voice(speaker or self.settings.gemini_tts_voice)
        safe_pace = max(0.5, min(2.0, float(pace)))
        style = self._tts_style(target, safe_pace)

        tts_key = (cleaned, target, voice, round(safe_pace, 2))
        cached_tts = self._cache_get(self._tts_cache, tts_key, self._cache_ttl)
        if cached_tts is not None:
            return cached_tts

        client = self._client_or_none()
        if client is None:
            return self._mock_speech(
                cleaned,
                target,
                voice,
                degraded=False,
                reason="Gemini is not configured",
            )

        try:
            interaction = client.interactions.create(
                model=self.settings.gemini_tts_model,
                input=[
                    {
                        "type": "user_input",
                        "content": [
                            {
                                "type": "text",
                                "text": cleaned,
                                "annotations": [{"type": "speech_metadata", "style": style}],
                            }
                        ],
                    }
                ],
                response_format={"type": "audio"},
                generation_config={"speech_config": [{"voice": voice}]},
            )
            audio_bytes = self._audio_from_interaction(interaction)
            if not audio_bytes:
                raise ValueError("Gemini returned empty audio")
            speech = SpeechResult(
                audio=audio_bytes,
                mime_type="audio/wav",
                duration_seconds=self._audio_duration(audio_bytes, cleaned),
                provider="gemini-tts",
                mode="live",
                is_mock=False,
            )
            self._cache_set(self._tts_cache, tts_key, speech)
            return speech
        except Exception as exc:
            logger.warning("Gemini TTS failed, using demo audio: %s", exc)
            return self._mock_speech(
                cleaned,
                target,
                voice,
                degraded=True,
                reason="Gemini voice could not be reached",
            )

    def speech_to_text(
        self,
        audio: bytes,
        filename: str,
        content_type: str | None,
        language: str | None = None,
    ) -> TranscriptResult:
        target = normalize_language(language)
        if not audio:
            raise AppError(
                "empty_audio",
                "That recording is empty.",
                hint="Record again and speak for at least a few seconds.",
                status_code=422,
            )
        if len(audio) > self.settings.max_stt_bytes:
            raise AppError(
                "audio_too_large",
                f"That recording is larger than {self.settings.max_stt_mb} MB.",
                hint="Record a shorter message, or upload a smaller audio file.",
                status_code=413,
            )
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "dictation.webm")[:80]
        mime = (content_type or "audio/webm").split(";")[0].strip().lower()
        if mime not in AUDIO_MIME_TYPES:
            raise AppError(
                "unsupported_audio",
                "That audio format is not supported.",
                hint="Use a WAV, MP3, M4A, OGG, or WebM recording.",
                status_code=415,
            )

        client = self._client_or_none()
        if client is None:
            return self._mock_transcript(target, degraded=False)

        try:
            interaction = client.interactions.create(
                model=self.settings.gemini_stt_model,
                input=[
                    {
                        "type": "audio",
                        "data": base64.b64encode(audio).decode("ascii"),
                        "mime_type": mime,
                    }
                ],
                generation_config={
                    "transcription_config": {
                        "language_codes": [GEMINI_LANGUAGE_CODES.get(target, "en-IN")],
                        "mode": "smart",
                    }
                },
            )
            transcript = (interaction.output_text or "").strip()
            if not transcript:
                raise ValueError("Gemini returned no transcript")
            return TranscriptResult(
                transcript=transcript,
                language_code=GEMINI_LANGUAGE_CODES.get(target, "en-IN"),
                provider="gemini-transcribe",
                mode="live",
                is_mock=False,
            )
        except Exception as exc:
            logger.warning("Gemini STT failed, using demo transcript: %s", exc)
            return self._mock_transcript(target, degraded=True)

    def analyze_image(
        self,
        image: bytes,
        content_type: str | None,
        language: str = "en",
    ) -> ExtractionResult:
        """Read all visible text off a photographed notice with Gemini Vision.

        The text is handed to the existing deterministic simplifier, so image
        uploads produce exactly the same structured explanation as PDFs and
        pasted text. That keeps the UI, the reply drafts, and the deadline logic
        unchanged.
        """
        target = normalize_language(language)
        if not image:
            raise AppError(
                "empty_image",
                "That photo is empty.",
                hint="Take another photo with the notice clearly in frame.",
                status_code=422,
            )
        if len(image) > self.settings.max_upload_bytes:
            raise AppError(
                "image_too_large",
                f"That photo is larger than {self.settings.max_upload_mb} MB.",
                hint="Take a smaller photo, or paste the notice text instead.",
                status_code=413,
            )
        mime = (content_type or "image/jpeg").split(";")[0].strip().lower()
        if mime not in IMAGE_MIME_TYPES:
            raise AppError(
                "unsupported_image",
                "That image format is not supported.",
                hint="Use a JPEG, PNG, WEBP, HEIC or HEIF photo.",
                status_code=415,
            )

        client = self._client_or_none()
        if client is None:
            raise AppError(
                "vision_not_configured",
                "Photo reading needs a Gemini API key.",
                hint="Add GEMINI_API_KEY to enable camera uploads, or paste the notice text.",
                status_code=503,
            )

        try:
            prompt = (
                "You are reading a photographed Indian legal or civic notice for a "
                "citizen-advice app. Transcribe every visible character, including "
                "English, Hindi, Marathi, Gujarati, Tamil, Telugu and Bengali text.\n"
                "Preserve line breaks, reference numbers, dates, amounts and names "
                "exactly as they appear. Do not summarise, translate, correct spelling, "
                "or add commentary.\n"
                f"If the image has no readable text, reply with exactly {_NO_TEXT_MARKER}."
            )
            interaction = self._create(
                client,
                model=self.settings.gemini_vision_model,
                input=[
                    {"type": "text", "text": prompt},
                    {
                        "type": "image",
                        "data": base64.b64encode(image).decode("ascii"),
                        "mime_type": mime,
                    },
                ],
                generation_config={"thinking_level": "low"},
            )
            text = (interaction.output_text or "").strip()
            if not text or text.upper().startswith(_NO_TEXT_MARKER):
                raise AppError(
                    "no_text_in_image",
                    "We could not read any text in that photo.",
                    hint="Hold the camera steady, fill the frame with the notice, and try again.",
                    status_code=422,
                )
            return ExtractionResult(
                text=text,
                provider="gemini-vision",
                mode="live",
                is_mock=False,
                warning=(
                    None
                    if target == "en"
                    else "The notice was read in its original language; the explanation below is in your chosen language."
                ),
                model=self.settings.gemini_vision_model,
            )
        except AppError:
            raise
        except Exception as exc:
            logger.warning("Gemini Vision failed: %s", exc)
            raise AppError(
                "vision_failed",
                "We could not read that photo right now.",
                hint="Try again in a moment, or paste the notice text instead.",
                status_code=502,
            ) from exc

    def ask_about_notice(
        self,
        *,
        question: str,
        notice_text: str,
        language: str = "en",
        notice_type: str = "generic",
        summary_body: str = "",
    ) -> AskResult:
        """Answer a citizen's follow-up question grounded in the notice text."""
        started = time.perf_counter()
        target = normalize_language(language)
        lang_name = LANGUAGE_NAMES.get(target, "English")
        client = self._client_or_none()
        if client is None:
            return self._mock_ask(
                question=question,
                notice_text=notice_text,
                target=target,
                notice_type=notice_type,
                summary_body=summary_body,
                degraded=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        try:
            prompt = (
                f"You are BRIEFCASE, a calm Indian civic and legal-awareness assistant. "
                f"Write your ENTIRE answer and all bullet points strictly in natural {lang_name} ({target}) script ONLY (no English sentences unless quoting a section number).\n"
                "Rules:\n"
                "- Base your answer strictly on the notice text and summary below.\n"
                "- Do not invent statutes, court dates, or amounts that are not in the notice.\n"
                "- Remind them clearly when a qualified advocate or free DLSA (helpline 15100) should verify.\n"
                "- End with 3 short actionable bullet points prefixed with '- '.\n\n"
                f"Notice type: {notice_type}\n"
                f"Plain-language summary: {summary_body[:1500]}\n\n"
                f"Notice excerpt:\n{notice_text[:8000]}\n\n"
                f"Citizen question: {question.strip()}"
            )
            interaction = self._create(
                client,
                model=self.settings.gemini_model,
                input=prompt,
            )
            raw = (interaction.output_text or "").strip()
            if not raw:
                raise ValueError("Gemini returned an empty answer")

            actions: list[str] = []
            answer_lines: list[str] = []
            for line in raw.splitlines():
                stripped = line.strip()
                if stripped.startswith(("- ", "• ", "* ")) and len(actions) < 4:
                    actions.append(stripped[2:].strip())
                else:
                    answer_lines.append(line)
            answer_text = "\n".join(answer_lines).strip() or raw
            if not actions:
                actions = [
                    "Keep a dated copy of the notice and envelope.",
                    "Check the reply deadline and prepare supporting receipts.",
                    "Call 15100 (NALSA) if you need free legal aid.",
                ]

            return AskResult(
                answer=answer_text,
                suggested_actions=actions[:3],
                provider="gemini",
                model=self.settings.gemini_model,
                mode="live",
                is_mock=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            logger.warning("Gemini Q&A failed, using deterministic fallback: %s", exc)
            return self._mock_ask(
                question=question,
                notice_text=notice_text,
                target=target,
                notice_type=notice_type,
                summary_body=summary_body,
                degraded=True,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    def customize_reply(
        self,
        *,
        notice_type: str,
        base_template: str,
        user_facts: str,
        sender_name: str = "",
        recipient_name: str = "",
        language: str = "en",
    ) -> ReplyCustomizeResult:
        """Tailor a conservative preliminary reply draft with user-provided facts."""
        started = time.perf_counter()
        target = normalize_language(language)
        lang_name = LANGUAGE_NAMES.get(target, "English")
        client = self._client_or_none()
        if client is None:
            return self._mock_customize_reply(
                base_template=base_template,
                user_facts=user_facts,
                sender_name=sender_name,
                recipient_name=recipient_name,
                target=target,
                degraded=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        try:
            prompt = (
                f"Tailor this preliminary legal-notice reply draft in clear, polite {lang_name}.\n"
                "Rules:\n"
                "- Preserve the conservative 'without prejudice' legal posture.\n"
                "- Incorporate the citizen's facts accurately without fabricating receipts or dates.\n"
                "- Keep placeholders in [square brackets] for anything not provided.\n"
                "- Return only the ready-to-send reply draft text.\n\n"
                f"Notice type: {notice_type}\n"
                f"Notice sender: {sender_name or '[Sender]'}\n"
                f"Citizen name: {recipient_name or '[Your Name]'}\n"
                f"Citizen facts to include: {user_facts.strip()}\n\n"
                f"Base template:\n{base_template[:6000]}"
            )
            interaction = self._create(
                client,
                model=self.settings.gemini_model,
                input=prompt,
            )
            draft = (interaction.output_text or "").strip()
            if not draft:
                raise ValueError("Gemini returned an empty reply draft")
            return ReplyCustomizeResult(
                customized_reply=draft,
                provider="gemini",
                model=self.settings.gemini_model,
                mode="live",
                is_mock=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            logger.warning("Gemini reply customizer failed, using template fallback: %s", exc)
            return self._mock_customize_reply(
                base_template=base_template,
                user_facts=user_facts,
                sender_name=sender_name,
                recipient_name=recipient_name,
                target=target,
                degraded=True,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    def create_live_token(
        self,
        *,
        language: str = "en",
        notice_summary: str = "",
    ) -> LiveTokenResult:
        """Mint a short-lived ephemeral token for Gemini Live without exposing the API key."""
        target = normalize_language(language)
        lang_name = LANGUAGE_NAMES.get(target, "English")
        if not self.settings.gemini_configured:
            return LiveTokenResult(
                token=None,
                model=self.settings.gemini_live_model,
                expires_at=None,
                mode="offline",
                is_mock=True,
                degraded=False,
                warning="GEMINI_API_KEY is not set; using local voice/Q&A fallback over /api/live/ws.",
            )
        try:
            from datetime import datetime, timedelta, timezone
            from google import genai
            from google.genai import types

            live_client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options={"api_version": "v1alpha", "timeout": 15000},
            )
            now = datetime.now(timezone.utc)
            expire_at = now + timedelta(minutes=15)
            new_session_at = now + timedelta(minutes=2)
            instruction = (
                f"You are BRIEFCASE, a calm Indian legal-awareness voice companion speaking {lang_name}. "
                "Explain notices simply, highlight deadlines, and suggest free DLSA legal aid (helpline 15100). "
                + (f"Current notice context: {notice_summary[:1200]}" if notice_summary else "")
            )
            auth_token = live_client.auth_tokens.create(
                config=types.CreateAuthTokenConfig(
                    uses=3,
                    expire_time=expire_at,
                    new_session_expire_time=new_session_at,
                    live_connect_constraints=types.LiveConnectConstraints(
                        model=f"models/{self.settings.gemini_live_model}",
                        config=types.LiveConnectConfig(
                            response_modalities=["AUDIO"],
                            system_instruction=instruction,
                        ),
                    ),
                )
            )
            token_name = getattr(auth_token, "name", None)
            if not token_name:
                raise ValueError("Empty ephemeral token returned")
            return LiveTokenResult(
                token=token_name,
                model=self.settings.gemini_live_model,
                expires_at=expire_at.isoformat(),
                mode="live",
                is_mock=False,
            )
        except Exception as exc:
            logger.warning("Ephemeral token creation unavailable, using WebSocket bridge: %s", exc)
            return LiveTokenResult(
                token=None,
                model=self.settings.gemini_live_model,
                expires_at=None,
                mode="live",
                is_mock=False,
                degraded=True,
                warning=(
                    "Direct browser ephemeral token could not be minted; "
                    "using the secure server WebSocket bridge (/api/live/ws) instead."
                ),
            )

    def create_live_client(self) -> Any | None:
        """Create a v1alpha genai.Client for server-side Live API WebSocket sessions."""
        if not self.settings.gemini_configured:
            return None
        try:
            from google import genai

            return genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options={"api_version": "v1alpha", "timeout": 30000},
            )
        except Exception as exc:
            logger.warning("Could not create Live API client: %s", exc)
            return None

    def personalized_guide(
        self,
        *,
        notice_type: str,
        notice_text: str,
        summary_body: str = "",
        user_profile: str = "senior_citizen",
        user_situation: str = "",
        language: str = "en",
    ) -> PersonalizedGuideResult:
        """Create a tailored, step-by-step guide on how to deal with this notice."""
        started = time.perf_counter()
        target = normalize_language(language)
        lang_name = LANGUAGE_NAMES.get(target, "English")
        client = self._client_or_none()
        if client is None:
            return self._mock_personalized_guide(
                notice_type=notice_type,
                user_profile=user_profile,
                user_situation=user_situation,
                target=target,
                degraded=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        try:
            prompt = (
                f"You are BRIEFCASE, helping an Indian citizen (profile: {user_profile}) deal with a {notice_type} legal notice.\n"
                f"Write EVERY JSON value strictly in natural {lang_name} ({target}) script ONLY (no English mix-up).\n"
                "Return valid JSON ONLY with exact keys: "
                '{"first_step": string, "action_plan": [string, ...], "avoid_list": [string, ...], "documents_needed": [string, ...]}.\n'
                "Keep sentences short, calm, respectful, and easy for an elderly person to follow. "
                "Do not invent dates or laws.\n"
                f"Citizen's personal note: {user_situation or 'None provided'}\n"
                f"Summary: {summary_body[:1000]}\n"
                f"Notice text:\n{notice_text[:5000]}"
            )
            interaction = self._create(
                client,
                model=self.settings.gemini_model,
                input=prompt,
            )
            import json as _json

            raw = (interaction.output_text or "").strip()
            cleaned = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
            parsed = _json.loads(cleaned)
            first_step = str(parsed.get("first_step") or "").strip()
            action_plan = [str(x).strip() for x in (parsed.get("action_plan") or []) if str(x).strip()][:5]
            avoid_list = [str(x).strip() for x in (parsed.get("avoid_list") or []) if str(x).strip()][:4]
            docs = [str(x).strip() for x in (parsed.get("documents_needed") or []) if str(x).strip()][:5]
            if not first_step or not action_plan:
                raise ValueError("Incomplete personalized guide JSON")
            return PersonalizedGuideResult(
                first_step=first_step,
                action_plan=action_plan,
                avoid_list=avoid_list or ["Do not ignore the deadline or throw away the envelope."],
                documents_needed=docs or ["Copy of the notice and postal envelope", "ID proof & payment receipts"],
                provider="gemini",
                model=self.settings.gemini_model,
                mode="live",
                is_mock=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            logger.warning("Gemini personalized guide failed, using rulebook fallback: %s", exc)
            return self._mock_personalized_guide(
                notice_type=notice_type,
                user_profile=user_profile,
                user_situation=user_situation,
                target=target,
                degraded=True,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    def close(self) -> None:
        client = self._client
        self._client = None
        if client is None:
            return
        closer = getattr(client, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # pragma: no cover - defensive shutdown
                pass

    # ------------------------------------------------------------------
    # Client helpers
    # ------------------------------------------------------------------

    def _client_or_none(self) -> Any | None:
        if not self.settings.gemini_configured or self._client_failed:
            return None
        if self._client is not None:
            return self._client
        try:
            from google import genai  # imported lazily so the demo boots without it

            bounded_timeout = min(float(self.settings.gemini_timeout), 8.0)
            self._client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options={
                    "api_version": "v1beta",
                    "timeout": int(bounded_timeout * 1000),
                    # Fail fast: a busy model should fall through to the
                    # lighter fallback instead of retrying for minutes.
                    "retry_options": {"attempts": 1},
                },
            )
            return self._client
        except Exception as exc:
            logger.error("Could not initialise the Gemini client: %s", exc)
            self._client_failed = True
            return None

    def _create(self, client: Any, *, model: str, **kwargs: Any) -> Any:
        """Call Gemini, trying the fallback models when the primary is busy.

        The primary model is the one named in the docs and env file. The
        fallbacks exist so a transient 503 during a demo degrades to a slightly
        older model instead of dropping straight to the offline fallback.
        """
        candidates = [model]
        for fallback in self.settings.gemini_fallback_models:
            if fallback and fallback not in candidates:
                candidates.append(fallback)

        # A model that just returned 503 is pushed to the back for a few
        # minutes, so repeated requests skip the dead wait.
        now = time.monotonic()
        deadline = now + max(8.0, min(18.0, self.settings.gemini_timeout * 2.1))
        cooling = {
            candidate: self._model_cooldowns.get(candidate, 0.0)
            for candidate in candidates
        }
        candidates.sort(key=lambda candidate: cooling[candidate] > now)

        last_error: Exception | None = None
        for idx, candidate in enumerate(candidates):
            if idx > 0 and time.monotonic() >= deadline:
                break
            try:
                interaction = client.interactions.create(model=candidate, **kwargs)
            except Exception as exc:
                last_error = exc
                self._model_cooldowns[candidate] = time.monotonic() + self._cooldown_seconds
                logger.warning("Gemini model %s failed: %s", candidate, exc)
                continue
            self._model_cooldowns.pop(candidate, None)
            if candidate != model:
                logger.info("Gemini fell back from %s to %s", model, candidate)
            return interaction

        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------------
    # Offline fallbacks
    # ------------------------------------------------------------------

    def _mock_translate(
        self,
        text: str,
        target: str,
        truncated: bool,
        *,
        degraded: bool,
        reason: str | None = None,
    ) -> TranslationResult:
        locale = self.locales.get(target)
        labels = self.locales.labels(target)
        phrases: dict[str, str] = dict(MOCK_PHRASES.get(target, {}))
        for notice_id, notice in locale.get("notices", {}).items():
            if not isinstance(notice, dict):
                continue
            english = self.locales.english_notice(notice_id)
            english_label = str(english.get("label", "")).strip()
            native_label = str(notice.get("label", "")).strip()
            if english_label and native_label:
                phrases[english_label] = native_label

        translated = text
        replacement_count = 0
        for phrase in sorted(phrases, key=len, reverse=True):
            if not phrase:
                continue
            pattern = re.compile(re.escape(phrase), re.IGNORECASE)
            translated, count = pattern.subn(phrases[phrase], translated)
            replacement_count += count

        badge = labels.get("offline_badge", "Offline demo")
        header = f"[{badge}]"
        warning = (
            "Offline phrasebook preview: key legal terms were translated, but the full "
            "sentence is not a complete Gemini translation. Add GEMINI_API_KEY for full translation."
        )
        if replacement_count == 0:
            warning = (
                "Offline preview: no known legal terms were found to translate. "
                "Add GEMINI_API_KEY for a complete Gemini translation."
            )
        if degraded:
            warning = f"{reason or 'Gemini could not be reached'}. " + warning

        return TranslationResult(
            text=f"{header}\n{translated}",
            provider="offline-phrasebook",
            mode="offline",
            is_mock=True,
            degraded=degraded,
            warning=warning,
            truncated=truncated,
        )

    def _mock_speech(
        self,
        text: str,
        language: str,
        speaker: str,
        *,
        degraded: bool,
        reason: str,
    ) -> SpeechResult:
        audio, duration = generate_demo_wav(text, language)
        warning = (
            "Gemini speech is not configured, so this is a soft demo tone. "
            "Use the device voice button to hear the full explanation read aloud."
        )
        if degraded:
            warning = (
                f"{reason}; using a soft demo tone instead. "
                "Use the device voice button to hear the full explanation."
            )
        return SpeechResult(
            audio=audio,
            mime_type="audio/wav",
            duration_seconds=duration,
            provider="offline-demo-tone",
            mode="offline",
            is_mock=True,
            degraded=degraded,
            warning=warning,
        )

    def _mock_transcript(self, language: str, *, degraded: bool) -> TranscriptResult:
        locale = self.locales.get(language)
        labels = self.locales.labels(language)
        notice = self.locales.notice(language, "cheque_bounce")
        summary = str(locale.get("summary_frame", "{topic}")).format(
            topic=notice.get("topic", ""),
            sender=labels.get("sender_unknown", "The sender"),
            allegation=notice.get("allegation", ""),
            date_clause=labels.get("date_clause_none", ""),
            consequence=notice.get("consequence", ""),
        )
        transcript = f"{notice.get('label', 'Legal notice')}\n\n{summary}"
        warning = (
            "Demo transcript: Gemini Transcribe is not configured, so this sample notice was "
            "inserted instead of transcribing your recording. Edit it or paste your own text."
        )
        if degraded:
            warning = (
                "Gemini speech-to-text could not be reached, so a sample notice was inserted. "
                "Edit it or paste your own text."
            )
        return TranscriptResult(
            transcript=transcript,
            language_code=GEMINI_LANGUAGE_CODES.get(language, "en-IN"),
            provider="offline-demo-transcript",
            mode="offline",
            is_mock=True,
            degraded=degraded,
            warning=warning,
        )

    def _mock_ask(
        self,
        *,
        question: str,
        notice_text: str,
        target: str,
        notice_type: str,
        summary_body: str,
        degraded: bool,
        latency_ms: int,
    ) -> AskResult:
        labels = self.locales.labels(target)
        badge = labels.get("offline_badge", "Offline demo")
        base_summary = summary_body.strip() or (
            f"This appears to be a {notice_type.replace('_', ' ')} notice."
        )
        answer = (
            f"[{badge}] Based on the deterministic rulebook analysis: {base_summary}\n\n"
            f"Regarding your question (“{question.strip()[:140]}”): "
            "verify every stated date and amount against your receipts or bank statement, "
            "respond in writing before the deadline expires, and consult an advocate or your "
            "District Legal Services Authority (free NALSA helpline: 15100) before making admissions."
        )
        warning = (
            "Gemini Q&A could not be reached; showing a deterministic rulebook guidance note."
            if degraded
            else "Offline demo Q&A: add GEMINI_API_KEY for tailored multilingual answers."
        )
        return AskResult(
            answer=answer,
            suggested_actions=[
                "Check the earliest deadline card above and save it to Google Calendar.",
                "Gather payment proofs, agreements, or correspondence.",
                "Contact Pune/District DLSA or call 15100 for free legal assistance.",
            ],
            provider="offline-rulebook-qa",
            model="deterministic-rulebook",
            mode="offline",
            is_mock=True,
            degraded=degraded,
            warning=warning,
            latency_ms=latency_ms,
        )

    def _mock_customize_reply(
        self,
        *,
        base_template: str,
        user_facts: str,
        sender_name: str,
        recipient_name: str,
        target: str,
        degraded: bool,
        latency_ms: int,
    ) -> ReplyCustomizeResult:
        labels = self.locales.labels(target)
        badge = labels.get("offline_badge", "Offline demo")
        filled = base_template.strip()
        if sender_name.strip():
            filled = filled.replace("[Sender]", sender_name.strip())
        if recipient_name.strip():
            filled = filled.replace("[Your Name]", recipient_name.strip())
        customized = (
            f"[{badge}]\n{filled}\n\n"
            f"Additional facts noted by recipient (without prejudice):\n"
            f"- {user_facts.strip()}"
        )
        warning = (
            "Gemini reply customizer could not be reached; inserted your facts onto the deterministic draft."
            if degraded
            else "Offline template fill: add GEMINI_API_KEY for full vernacular reply tailoring."
        )
        return ReplyCustomizeResult(
            customized_reply=customized,
            provider="offline-template-fill",
            model="deterministic-rulebook",
            mode="offline",
            is_mock=True,
            degraded=degraded,
            warning=warning,
            latency_ms=latency_ms,
        )

    def _mock_personalized_guide(
        self,
        *,
        notice_type: str,
        user_profile: str,
        user_situation: str,
        target: str,
        degraded: bool,
        latency_ms: int,
    ) -> PersonalizedGuideResult:
        from server.services.content import get_guide

        guide = get_guide(notice_type, target)
        profile_label = user_profile.replace("_", " ").title()
        first = (
            f"Stay calm ({profile_label}). Keep the original notice and envelope safe, "
            "note the earliest deadline date above, and avoid making any rushed cash payment without a receipt."
        )
        if user_situation.strip():
            first += f" Based on your note (“{user_situation.strip()[:120]}”), gather proof supporting those facts today."

        action_plan = [f"{s.title}: {s.detail}" for s in guide.steps[:4]]
        if not action_plan:
            action_plan = [
                "Read the highlighted deadline and amount carefully.",
                "Collect your receipts, bank statements, or agreement.",
                "Send a polite written reply before the deadline via Registered Post.",
                "Call the free NALSA helpline 15100 or visit your Pune/District DLSA.",
            ]
        avoid_list = list(guide.mistakes[:3]) or [
            "Do not ignore the notice or miss the reply deadline.",
            "Do not reply only over phone calls without written proof.",
            "Do not sign blank papers or hand over cash without a signed receipt.",
        ]
        docs = list(guide.documents[:4]) or [
            "The legal notice and postal envelope",
            "Payment proofs / bank statements / UPI screenshots",
            "ID proof (Aadhaar / Voter ID) for DLSA help",
        ]
        warning = (
            "Gemini personalised guide could not be reached; built from the deterministic legal playbook."
            if degraded
            else "Offline playbook guide: add GEMINI_API_KEY for fully custom multilingual advice."
        )
        return PersonalizedGuideResult(
            first_step=first,
            action_plan=action_plan,
            avoid_list=avoid_list,
            documents_needed=docs,
            provider="offline-playbook-guide",
            model="deterministic-rulebook",
            mode="offline",
            is_mock=True,
            degraded=degraded,
            warning=warning,
            latency_ms=latency_ms,
        )

    # ------------------------------------------------------------------
    # Small utilities
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_voice(requested: str) -> str:
        candidate = (requested or "").strip()
        if candidate in GEMINI_TTS_VOICES:
            return candidate
        # Accept a case-insensitive match so GEMINI_TTS_VOICE=kore still works.
        for voice in GEMINI_TTS_VOICES:
            if voice.lower() == candidate.lower():
                return voice
        return DEFAULT_VOICE

    @staticmethod
    def _tts_style(language: str, pace: float) -> str:
        if pace > 1.15:
            speed = "speaking a little faster"
        elif pace < 0.9:
            speed = "speaking slowly and clearly"
        else:
            speed = "speaking at a natural pace"
        return (
            f"calm, clear, friendly legal-aid adviser, {speed}; "
            "neutral Indian accent, no dramatisation"
        )

    @staticmethod
    def _gemini_code(code: str, default: str = "en-IN") -> str:
        normalized = (code or "").strip().lower().replace("_", "-")
        if normalized == "auto":
            return "auto"
        if normalized in GEMINI_LANGUAGE_CODES:
            return GEMINI_LANGUAGE_CODES[normalized]
        if normalized.endswith("-in"):
            base = normalized.split("-", 1)[0]
            if base in GEMINI_LANGUAGE_CODES:
                # Gemini expects BCP-47 casing (en-IN), not en-in.
                return GEMINI_LANGUAGE_CODES[base]
        return default

    @staticmethod
    def _cut_at_sentence(text: str, limit: int) -> str:
        candidate = text[:limit]
        boundary = max(
            candidate.rfind(". "),
            candidate.rfind("। "),
            candidate.rfind("? "),
            candidate.rfind("! "),
        )
        if boundary > limit * 0.55:
            return candidate[: boundary + 1].strip()
        return candidate.strip()

    @staticmethod
    def _audio_from_interaction(interaction: Any) -> bytes:
        """Extract audio bytes across SDK versions (base64 str or raw bytes)."""
        audio = getattr(interaction, "output_audio", None)
        data = getattr(audio, "data", None) if audio is not None else None
        if isinstance(data, bytes):
            return data
        if isinstance(data, str) and data:
            try:
                return base64.b64decode(data, validate=False)
            except Exception:
                return b""
        # Raw REST shape: steps[].content[] with type == "audio".
        for step in getattr(interaction, "steps", []) or []:
            for content in getattr(step, "content", []) or []:
                if getattr(content, "type", None) == "audio":
                    payload = getattr(content, "data", None)
                    if isinstance(payload, str) and payload:
                        return base64.b64decode(payload, validate=False)
        return b""

    @staticmethod
    def _audio_duration(audio: bytes, text: str) -> float:
        try:
            with wave.open(io.BytesIO(audio), "rb") as wav:
                frames = wav.getnframes()
                rate = wav.getframerate()
                if rate > 0:
                    return round(frames / rate, 2)
        except Exception:
            pass
        # Gemini TTS speaks at roughly 14 characters per second.
        return round(max(1.0, min(60.0, math.ceil(len(text) / 14.0))), 2)


@lru_cache(maxsize=1)
def get_gemini_service() -> GeminiService:
    return GeminiService()
