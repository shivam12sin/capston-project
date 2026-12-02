"""
Private Storage Abstraction for ECG Recordings and Medical Documents.

Security Guarantees:
- Randomized UUID-based storage keys (never trusts user-supplied filenames/paths).
- Strict path-traversal validation (`..`, leading slashes, null bytes rejected).
- Never exposes local filesystem paths or public object URLs.
- Supports local private filesystem in development and an S3-compatible adapter
  for cloud deployment (requires explicit `STORAGE_BACKEND=s3` and `S3_BUCKET`).
"""

import os
import re
import uuid
from abc import ABC, abstractmethod
from typing import Optional

from backend.config import PRIVATE_STORAGE_DIR, S3_BUCKET, S3_ENDPOINT_URL, S3_REGION, STORAGE_BACKEND

_SAFE_KEY_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9/_\-.]{1,240}$")


def validate_storage_key(storage_key: str) -> str:
    """Reject empty, absolute, or path-traversal storage keys."""
    if (
        not storage_key
        or "\x00" in storage_key
        or ".." in storage_key
        or storage_key.startswith("/")
        or storage_key.startswith("\\")
        or "\\" in storage_key
        or not _SAFE_KEY_RE.match(storage_key)
    ):
        raise ValueError("Invalid or unsafe storage key.")
    return storage_key


def build_storage_key(clinic_id: str, study_id: str, artifact_name: str) -> str:
    """Generate a randomized, clinic-scoped storage key independent of user filenames."""
    clean_artifact = re.sub(r"[^a-zA-Z0-9_.\-]", "_", artifact_name)[:48] or "payload.bin"
    rand_prefix = uuid.uuid4().hex[:12]
    key = f"clinics/{clinic_id}/studies/{study_id}/{rand_prefix}_{clean_artifact}"
    return validate_storage_key(key)


class StorageBackend(ABC):
    """Abstract private object storage interface."""

    @abstractmethod
    def put_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        """Persist raw bytes privately under `storage_key`."""

    @abstractmethod
    def get_bytes(self, storage_key: str) -> bytes:
        """Retrieve raw bytes for an authorized caller."""

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Delete an object if it exists."""

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        """Return True if the object exists."""


class LocalPrivateStorage(StorageBackend):
    """Local private filesystem storage for development and testing."""

    def __init__(self, base_dir: Optional[str] = None) -> None:
        self.base_dir = os.path.abspath(base_dir or os.environ.get("PRIVATE_STORAGE_DIR", PRIVATE_STORAGE_DIR))
        os.makedirs(self.base_dir, exist_ok=True)

    def _resolve_path(self, storage_key: str) -> str:
        safe_key = validate_storage_key(storage_key)
        candidate = os.path.abspath(os.path.join(self.base_dir, safe_key))
        if os.path.commonpath([self.base_dir, candidate]) != self.base_dir:
            raise ValueError("Storage path escapes private storage root.")
        return candidate

    def put_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        target = self._resolve_path(storage_key)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)

    def get_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_path(storage_key)
        if not os.path.isfile(target):
            raise FileNotFoundError("Stored study artifact not found.")
        with open(target, "rb") as f:
            return f.read()

    def delete(self, storage_key: str) -> None:
        target = self._resolve_path(storage_key)
        if os.path.isfile(target):
            os.remove(target)

    def exists(self, storage_key: str) -> bool:
        try:
            target = self._resolve_path(storage_key)
            return os.path.isfile(target)
        except ValueError:
            return False


class S3PrivateStorage(StorageBackend):
    """
    Private S3-compatible object storage adapter for cloud deployment.
    Requires `STORAGE_BACKEND=s3`, `S3_BUCKET`, and `boto3` installed and configured.
    """

    def __init__(
        self,
        bucket: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        region_name: Optional[str] = None,
    ) -> None:
        self.bucket = bucket or os.environ.get("S3_BUCKET", S3_BUCKET)
        if not self.bucket:
            raise RuntimeError("S3_BUCKET must be configured when STORAGE_BACKEND=s3.")
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError("boto3 is required when STORAGE_BACKEND=s3.") from exc

        endpoint = endpoint_url or os.environ.get("S3_ENDPOINT_URL", S3_ENDPOINT_URL) or None
        region = region_name or os.environ.get("S3_REGION", S3_REGION) or "us-east-1"
        self._client = boto3.client("s3", endpoint_url=endpoint, region_name=region)

    def put_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        safe_key = validate_storage_key(storage_key)
        self._client.put_object(
            Bucket=self.bucket,
            Key=safe_key,
            Body=data,
            ContentType=content_type,
            ACL="private",
            ServerSideEncryption="AES256",
        )

    def get_bytes(self, storage_key: str) -> bytes:
        safe_key = validate_storage_key(storage_key)
        obj = self._client.get_object(Bucket=self.bucket, Key=safe_key)
        return obj["Body"].read()

    def delete(self, storage_key: str) -> None:
        safe_key = validate_storage_key(storage_key)
        self._client.delete_object(Bucket=self.bucket, Key=safe_key)

    def exists(self, storage_key: str) -> bool:
        safe_key = validate_storage_key(storage_key)
        try:
            self._client.head_object(Bucket=self.bucket, Key=safe_key)
            return True
        except Exception:
            return False


def get_storage_backend() -> StorageBackend:
    """Resolve the active private storage backend from environment configuration."""
    backend = os.environ.get("STORAGE_BACKEND", STORAGE_BACKEND).strip().lower()
    if backend == "s3":
        return S3PrivateStorage()
    if backend == "local":
        return LocalPrivateStorage()
    raise RuntimeError(f"Unsupported STORAGE_BACKEND '{backend}'. Expected 'local' or 's3'.")
