"""In-memory ObjectStorage fake for fast, deterministic unit and API tests."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import NotFoundError
from app.platform.storage.base import ObjectInfo, PresignedUpload
from app.platform.storage.keys import (
    validate_bucket_name,
    validate_content_type,
    validate_storage_key,
)


@dataclass(frozen=True)
class StoredObject:
    data: bytes
    content_type: str | None
    cache_control: str | None
    etag: str


@dataclass(frozen=True)
class PresignedExpectation:
    bucket: str
    key: str
    content_type: str
    max_size_bytes: int


class InMemoryObjectStorage:
    """Test double satisfying `ObjectStorage` without network or S3 dependencies."""

    def __init__(self, public_endpoint_url: str = "http://storage.test") -> None:
        self.public_endpoint_url = public_endpoint_url.rstrip("/")
        self._objects: dict[tuple[str, str], StoredObject] = {}
        self.presigned_uploads: list[PresignedExpectation] = []

    def check_bucket(self, *, bucket: str) -> None:
        validate_bucket_name(bucket)

    def presign_upload(
        self, *, bucket: str, key: str, content_type: str, max_size_bytes: int, expires_in: int
    ) -> PresignedUpload:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        clean_type = validate_content_type(content_type)
        if max_size_bytes <= 0:
            raise ValueError("max_size_bytes must be positive.")
        if expires_in <= 0:
            raise ValueError("expires_in must be positive.")
        self.presigned_uploads.append(
            PresignedExpectation(
                bucket=safe_bucket,
                key=safe_key,
                content_type=clean_type,
                max_size_bytes=max_size_bytes,
            )
        )
        url = (
            f"{self.public_endpoint_url}/{safe_bucket}/{safe_key}"
            f"?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires={expires_in}"
        )
        return PresignedUpload(
            url=url,
            method="PUT",
            headers={"Content-Type": clean_type},
            key=safe_key,
            expires_in_seconds=expires_in,
        )

    def presign_download(self, *, bucket: str, key: str, expires_in: int) -> str:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        if expires_in <= 0:
            raise ValueError("expires_in must be positive.")
        return (
            f"{self.public_endpoint_url}/{safe_bucket}/{safe_key}"
            f"?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires={expires_in}"
        )

    def head(self, *, bucket: str, key: str) -> ObjectInfo | None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        stored = self._objects.get((safe_bucket, safe_key))
        if stored is None:
            return None
        return ObjectInfo(
            key=safe_key,
            size_bytes=len(stored.data),
            content_type=stored.content_type,
            etag=stored.etag,
        )

    def download_to_path(self, *, bucket: str, key: str, path: str) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        stored = self._objects.get((safe_bucket, safe_key))
        if stored is None:
            raise NotFoundError("Storage object not found.", code="storage_object_not_found")
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(stored.data)

    def upload_from_path(
        self, *, bucket: str, key: str, path: str, content_type: str, cache_control: str | None
    ) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        clean_type = validate_content_type(content_type)
        data = Path(path).read_bytes()
        self.put_bytes(
            bucket=safe_bucket,
            key=safe_key,
            data=data,
            content_type=clean_type,
            cache_control=cache_control,
        )

    def delete(self, *, bucket: str, key: str) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        self._objects.pop((safe_bucket, safe_key), None)

    def put_bytes(
        self,
        *,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str | None = "application/octet-stream",
        cache_control: str | None = None,
    ) -> None:
        """Helper for tests to simulate direct-to-storage client uploads."""
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        etag = hashlib.md5(data, usedforsecurity=False).hexdigest()
        self._objects[(safe_bucket, safe_key)] = StoredObject(
            data=data,
            content_type=content_type,
            cache_control=cache_control,
            etag=etag,
        )

    def get_bytes(self, *, bucket: str, key: str) -> bytes | None:
        stored = self._objects.get((validate_bucket_name(bucket), validate_storage_key(key)))
        return None if stored is None else stored.data

    def get_object(self, *, bucket: str, key: str) -> StoredObject | None:
        return self._objects.get((validate_bucket_name(bucket), validate_storage_key(key)))

    def list_keys(self, *, bucket: str, prefix: str = "") -> list[str]:
        safe_bucket = validate_bucket_name(bucket)
        return sorted(
            obj_key
            for (obj_bucket, obj_key) in self._objects
            if obj_bucket == safe_bucket and obj_key.startswith(prefix)
        )


def _validate_content_type(content_type: str) -> str:
    cleaned = content_type.strip()
    if not cleaned:
        raise ValueError("content_type cannot be blank.")
    return cleaned
