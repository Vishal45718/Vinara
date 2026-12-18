"""Object storage interface. Implementations (MinIO/S3 in T11) must satisfy this Protocol.

Keys are immutable: callers never overwrite an existing key (see ADR-007).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PresignedUpload:
    url: str
    method: str
    headers: dict[str, str]
    key: str
    expires_in_seconds: int


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    size_bytes: int
    content_type: str | None
    etag: str | None


class ObjectStorage(Protocol):
    def check_bucket(self, *, bucket: str) -> None: ...

    def presign_upload(
        self, *, bucket: str, key: str, content_type: str, max_size_bytes: int, expires_in: int
    ) -> PresignedUpload: ...

    def presign_download(self, *, bucket: str, key: str, expires_in: int) -> str: ...

    def head(self, *, bucket: str, key: str) -> ObjectInfo | None: ...

    def download_to_path(self, *, bucket: str, key: str, path: str) -> None: ...

    def upload_from_path(
        self, *, bucket: str, key: str, path: str, content_type: str, cache_control: str | None
    ) -> None: ...

    def delete(self, *, bucket: str, key: str) -> None: ...
