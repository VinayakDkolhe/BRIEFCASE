"""Encrypted object storage.

Two backends are supported:

- ``local``: files under ``OBJECT_STORE_DIR``. Good for development.
- ``s3``: any S3-compatible bucket (AWS S3, Cloudflare R2, MinIO, Backblaze).

Both store *encrypted* bytes. Encryption happens here, before the bytes reach
the disk or the bucket, so the storage provider never sees a readable notice.
"""

from __future__ import annotations

import logging
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from server.config import get_settings
from server.security import decrypt_bytes, encrypt_bytes

logger = logging.getLogger(__name__)


class ObjectStoreError(RuntimeError):
    """A citizen-safe storage failure."""


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...


class LocalObjectStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        cleaned = key.strip().lstrip("/")
        if not cleaned or ".." in Path(cleaned).parts:
            raise ObjectStoreError("Invalid object key")
        path = (self.root / cleaned).resolve()
        if self.root.resolve() not in path.parents and path != self.root.resolve():
            raise ObjectStoreError("Invalid object key")
        return path

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = encrypt_bytes(data)
        # Write atomically so a crash cannot leave a half-written document.
        fd, temp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            payload = path.read_bytes()
        except FileNotFoundError as exc:
            raise ObjectStoreError("That document is no longer available") from exc
        return decrypt_bytes(payload)

    def delete(self, key: str) -> None:
        path = self._path(key)
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class S3ObjectStore:
    def __init__(self, settings) -> None:  # noqa: ANN001 - Settings is a dataclass
        import boto3

        if not settings.s3_bucket:
            raise ObjectStoreError("S3_BUCKET is not configured")
        self.bucket = settings.s3_bucket
        self.prefix = settings.s3_prefix.strip("/")
        self.client = boto3.client(
            "s3",
            region_name=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url or None,
            aws_access_key_id=settings.s3_access_key or None,
            aws_secret_access_key=settings.s3_secret_key or None,
        )

    def _key(self, key: str) -> str:
        cleaned = key.strip().lstrip("/")
        if not cleaned or ".." in Path(cleaned).parts:
            raise ObjectStoreError("Invalid object key")
        return f"{self.prefix}/{cleaned}" if self.prefix else cleaned

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=self._key(key),
            Body=encrypt_bytes(data),
            ContentType="application/octet-stream",
            ServerSideEncryption="AES256",
        )

    def get(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self._key(key))
        except Exception as exc:  # boto3 raises ClientError
            raise ObjectStoreError("That document is no longer available") from exc
        return decrypt_bytes(response["Body"].read())

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._key(key))
        except Exception as exc:
            logger.warning("Could not delete S3 object %s: %s", key, exc)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            return True
        except Exception:
            return False


@lru_cache(maxsize=1)
def get_object_store() -> ObjectStore:
    settings = get_settings()
    if settings.object_store_backend == "s3":
        logger.info("Using S3 object storage bucket=%s", settings.s3_bucket)
        return S3ObjectStore(settings)
    logger.info("Using local encrypted object storage at %s", settings.object_store_dir)
    return LocalObjectStore(settings.object_store_dir)
