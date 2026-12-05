"""Application configuration.

All values are read from environment variables (or a local .env file) once at
startup. Nothing here performs network access, so the app can always boot in a
fully offline demo mode.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    cleaned = raw.strip()
    return cleaned or default


def _env_str_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    values = [part.strip() for part in raw.split(",")]
    cleaned = tuple(value for value in values if value)
    return cleaned or default


def _env_int_list(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    values: list[int] = []
    for part in raw.split(","):
        try:
            values.append(int(part.strip()))
        except (TypeError, ValueError):
            continue
    return tuple(sorted(set(max(0, value) for value in values), reverse=True)) or default


@dataclass(frozen=True, slots=True)
class Settings:
    app_name: str
    version: str
    environment: str
    debug: bool
    host: str
    port: int
    timezone: str
    trust_proxy: bool

    base_dir: Path
    static_dir: Path
    templates_dir: Path
    data_dir: Path

    gemini_api_key: str
    gemini_model: str
    gemini_vision_model: str
    gemini_tts_model: str
    gemini_stt_model: str
    gemini_live_model: str
    gemini_fallback_models: tuple[str, ...]
    gemini_tts_voice: str
    gemini_timeout: float
    google_cloud_vision_api_key: str

    max_upload_mb: int
    max_pdf_pages: int
    max_text_chars: int
    max_tts_chars: int
    max_translate_chars: int
    max_stt_mb: int

    rate_limit_analyze: int
    rate_limit_voice: int
    rate_limit_window_seconds: int

    # Persistence
    database_url: str
    redis_url: str
    encryption_key: str
    session_cookie_name: str
    session_ttl_days: int
    otp_ttl_minutes: int
    otp_max_attempts: int
    otp_dev_mode: bool

    # Object storage
    object_store_backend: str
    object_store_dir: Path
    s3_bucket: str
    s3_prefix: str
    s3_region: str
    s3_endpoint_url: str
    s3_access_key: str
    s3_secret_key: str

    # SMS / OTP delivery
    sms_provider: str
    msg91_auth_key: str
    msg91_sender_id: str
    msg91_template_id: str

    # Retention and jobs
    deletion_grace_days: int
    data_retention_days: int
    audit_retention_days: int
    ocr_max_pages: int
    reminder_offsets: tuple[int, ...]

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def cloud_vision_configured(self) -> bool:
        return bool(self.google_cloud_vision_api_key)

    @property
    def accounts_configured(self) -> bool:
        return bool(self.database_url)

    @property
    def cookie_secure(self) -> bool:
        return self.is_production

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def mode(self) -> str:
        return "live" if self.gemini_configured else "offline-demo"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_stt_bytes(self) -> int:
        return self.max_stt_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    environment = _env_str("APP_ENV", "development").lower()
    debug_default = environment not in {"production", "prod"}
    return Settings(
        app_name="NyayaDost",
        version="1.0.0",
        environment=environment,
        debug=_env_bool("APP_DEBUG", debug_default),
        host=_env_str("APP_HOST", "127.0.0.1"),
        port=_env_int("APP_PORT", 8000, 1, 65535),
        timezone=_env_str("APP_TIMEZONE", "Asia/Kolkata"),
        trust_proxy=_env_bool("TRUST_PROXY", False),
        base_dir=BASE_DIR,
        static_dir=BASE_DIR / "static",
        templates_dir=BASE_DIR / "templates",
        data_dir=BASE_DIR / "server" / "data",
        gemini_api_key=_env_str("GEMINI_API_KEY", ""),
        gemini_model=_env_str("GEMINI_MODEL", "gemini-4-hydrogen"),
        gemini_vision_model=_env_str("GEMINI_VISION_MODEL", "gemini-4-hydrogen"),
        gemini_tts_model=_env_str("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"),
        gemini_stt_model=_env_str("GEMINI_STT_MODEL", "gemini-3.5-transcribe"),
        gemini_live_model=_env_str("GEMINI_LIVE_MODEL", "gemini-4-live"),
        gemini_fallback_models=_env_str_list(
            "GEMINI_FALLBACK_MODELS",
            ("gemini-3.6-flash", "gemini-3.5-flash"),
        ),
        gemini_tts_voice=_env_str("GEMINI_TTS_VOICE", "Kore"),
        gemini_timeout=_env_float("GEMINI_TIMEOUT", 30.0, 5.0, 120.0),
        google_cloud_vision_api_key=_env_str("GOOGLE_CLOUD_VISION_API_KEY", ""),
        max_upload_mb=_env_int("MAX_UPLOAD_MB", 10, 1, 50),
        max_pdf_pages=_env_int("MAX_PDF_PAGES", 60, 1, 300),
        max_text_chars=_env_int("MAX_TEXT_CHARS", 50000, 1000, 200000),
        max_tts_chars=_env_int("MAX_TTS_CHARS", 900, 100, 2500),
        max_translate_chars=_env_int("MAX_TRANSLATE_CHARS", 5000, 500, 20000),
        max_stt_mb=_env_int("MAX_STT_MB", 10, 1, 50),
        rate_limit_analyze=_env_int("RATE_LIMIT_ANALYZE", 30, 1, 1000),
        rate_limit_voice=_env_int("RATE_LIMIT_VOICE", 25, 1, 1000),
        rate_limit_window_seconds=_env_int("RATE_LIMIT_WINDOW_SECONDS", 60, 10, 3600),
        database_url=_env_str(
            "DATABASE_URL",
            "postgresql+psycopg://nyayadost:nyayadost@127.0.0.1:5432/nyayadost",
        ),
        redis_url=_env_str("REDIS_URL", "redis://127.0.0.1:6379/0"),
        encryption_key=_env_str("APP_ENCRYPTION_KEY", ""),
        session_cookie_name=_env_str("SESSION_COOKIE_NAME", "nyayadost_session"),
        session_ttl_days=_env_int("SESSION_TTL_DAYS", 30, 1, 365),
        otp_ttl_minutes=_env_int("OTP_TTL_MINUTES", 5, 1, 30),
        otp_max_attempts=_env_int("OTP_MAX_ATTEMPTS", 5, 1, 10),
        otp_dev_mode=_env_bool("OTP_DEV_MODE", True),
        object_store_backend=_env_str("OBJECT_STORE", "local").lower(),
        object_store_dir=Path(
            _env_str("OBJECT_STORE_DIR", str(BASE_DIR / "data" / "objects"))
        ).expanduser(),
        s3_bucket=_env_str("S3_BUCKET", ""),
        s3_prefix=_env_str("S3_PREFIX", "nyayadost"),
        s3_region=_env_str("S3_REGION", "ap-south-1"),
        s3_endpoint_url=_env_str("S3_ENDPOINT_URL", ""),
        s3_access_key=_env_str("S3_ACCESS_KEY", ""),
        s3_secret_key=_env_str("S3_SECRET_KEY", ""),
        sms_provider=_env_str("SMS_PROVIDER", "console").lower(),
        msg91_auth_key=_env_str("MSG91_AUTH_KEY", ""),
        msg91_sender_id=_env_str("MSG91_SENDER_ID", ""),
        msg91_template_id=_env_str("MSG91_TEMPLATE_ID", ""),
        deletion_grace_days=_env_int("DELETION_GRACE_DAYS", 30, 0, 365),
        data_retention_days=_env_int("DATA_RETENTION_DAYS", 365, 30, 3650),
        audit_retention_days=_env_int("AUDIT_RETENTION_DAYS", 365, 30, 3650),
        ocr_max_pages=_env_int("OCR_MAX_PAGES", 20, 1, 100),
        reminder_offsets=_env_int_list("REMINDER_OFFSETS", (7, 3, 1, 0)),
    )
