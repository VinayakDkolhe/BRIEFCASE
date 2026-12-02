"""Encryption, phone normalisation, OTP and session helpers.

Everything sensitive is encrypted or hashed before it reaches the database or
the object store. The same module is used by the API and the background worker,
so there is one implementation to audit.

Encryption keys
---------------
Set ``APP_ENCRYPTION_KEY`` in production. In development, if it is empty, a
stable key is created once in ``.dev_secret`` (permission 0600) so restarts do
not lose access to local data. The file is git-ignored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from server.config import BASE_DIR, get_settings

_DEV_SECRET_FILE = BASE_DIR / ".dev_secret"
_PHONE_RE = re.compile(r"\D+")


class EncryptionUnavailable(RuntimeError):
    """Raised when no production encryption key is configured."""


def _fernet_from(raw: str) -> Fernet:
    raw = raw.strip()
    if not raw:
        raise EncryptionUnavailable("APP_ENCRYPTION_KEY is empty")
    # Accept a real Fernet key, or derive one from any long passphrase.
    try:
        return Fernet(raw.encode("ascii"))
    except (ValueError, TypeError):
        digest = hashlib.sha256(raw.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def _read_or_create_dev_secret() -> str:
    if _DEV_SECRET_FILE.exists():
        return _DEV_SECRET_FILE.read_text(encoding="utf-8").strip()
    key = Fernet.generate_key().decode("ascii")
    # 0o600: only this user can read the key.
    fd = os.open(_DEV_SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(key)
    return key


@lru_cache(maxsize=1)
def get_fernet() -> Fernet:
    settings = get_settings()
    raw = settings.encryption_key
    if not raw:
        if settings.is_production:
            raise EncryptionUnavailable(
                "Set APP_ENCRYPTION_KEY before running in production."
            )
        raw = _read_or_create_dev_secret()
    return _fernet_from(raw)


@lru_cache(maxsize=8)
def _derived_key(label: str) -> bytes:
    key = get_fernet()._signing_key  # Fernet's key is stable across instances.
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"nyayadost-v1",
        info=label.encode("utf-8"),
    )
    return hkdf.derive(key)


def encrypt_text(value: str) -> str:
    return get_fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(value: str | None) -> str:
    if not value:
        return ""
    try:
        return get_fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        # A key rotation or corrupted row should not crash a whole page.
        return ""


def encrypt_bytes(value: bytes) -> bytes:
    return get_fernet().encrypt(value)


def decrypt_bytes(value: bytes) -> bytes:
    try:
        return get_fernet().decrypt(value)
    except (InvalidToken, ValueError) as exc:
        raise EncryptionUnavailable("Stored object could not be decrypted") from exc


def normalize_phone(raw: str) -> str:
    """Return an Indian mobile number as ``+91XXXXXXXXXX``.

    Accepts ``9876543210``, ``09876543210``, ``919876543210`` and
    ``+91 98765 43210``. Raises ``ValueError`` for anything else.
    """
    digits = _PHONE_RE.sub("", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise ValueError("Enter a valid 10-digit Indian mobile number")
    return "+91" + digits


def mask_phone(normalized: str) -> str:
    digits = _PHONE_RE.sub("", normalized)
    if len(digits) < 4:
        return "****"
    return "+91 ******" + digits[-4:]


def phone_hash(normalized: str) -> str:
    return hmac.new(
        _derived_key("phone-lookup"), normalized.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def hash_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    return hmac.new(
        _derived_key("ip-lookup"), ip.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:32]


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(phone_digest: str, code: str) -> str:
    message = f"{phone_digest}:{code}".encode("utf-8")
    return hmac.new(_derived_key("otp-code"), message, hashlib.sha256).hexdigest()


def otp_matches(phone_digest: str, code: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_otp(phone_digest, code), stored_hash)


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    return hmac.new(
        _derived_key("session-token"), token.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def stable_object_key(prefix: str, suffix: str = "") -> str:
    """A random, non-guessable object key with an optional extension."""
    token = secrets.token_hex(16)
    clean_suffix = suffix if suffix.startswith(".") else f".{suffix}" if suffix else ""
    return f"{prefix.strip('/')}/{token}{clean_suffix}"


def key_file_path() -> Path:
    return _DEV_SECRET_FILE
