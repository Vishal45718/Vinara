"""Unit tests for InMemoryObjectStorage, S3ObjectStorage, bucket bootstrap, and DI wiring."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import ObjectStorageDep, get_object_storage
from app.core.config import Settings
from app.core.errors import NotFoundError, StorageError
from app.platform.storage import (
    InMemoryObjectStorage,
    ObjectStorage,
    S3ObjectStorage,
    ensure_private_buckets,
)


class FakeS3Client:
    """Minimal botocore-shaped fake verifying S3 calls and error mapping."""

    def __init__(self) -> None:
        self.head_bucket_errors: dict[str, Exception] = {}
        self.existing_buckets: set[str] = set()
        self.created_buckets: list[dict[str, Any]] = []
        self.public_access_blocks: list[dict[str, Any]] = []
        self.deleted_policies: list[str] = []
        self.head_error: Exception | None = None
        self.download_error: Exception | None = None
        self.upload_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.presign_error: Exception | None = None
        self.public_access_error: Exception | None = None

    def head_bucket(self, *, Bucket: str) -> None:
        if Bucket in self.head_bucket_errors:
            raise self.head_bucket_errors[Bucket]
        if Bucket not in self.existing_buckets:
            raise ClientError(
                {
                    "Error": {"Code": "404", "Message": "Not Found"},
                    "ResponseMetadata": {"HTTPStatusCode": 404},
                },
                "HeadBucket",
            )

    def create_bucket(self, **kwargs: Any) -> None:
        self.created_buckets.append(kwargs)
        self.existing_buckets.add(kwargs["Bucket"])

    def put_public_access_block(self, **kwargs: Any) -> None:
        if self.public_access_error is not None:
            raise self.public_access_error
        self.public_access_blocks.append(kwargs)

    def delete_bucket_policy(self, *, Bucket: str) -> None:
        self.deleted_policies.append(Bucket)

    def generate_presigned_url(
        self, ClientMethod: str, Params: dict[str, Any], ExpiresIn: int, HttpMethod: str
    ) -> str:
        if self.presign_error is not None:
            raise self.presign_error
        return f"https://public.example.test/{Params['Bucket']}/{Params['Key']}?method={HttpMethod}&ttl={ExpiresIn}"

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if self.head_error is not None:
            raise self.head_error
        return {"ContentLength": 42, "ContentType": "audio/flac", "ETag": '"abc123"'}

    def download_file(self, bucket: str, key: str, filename: str) -> None:
        if self.download_error is not None:
            raise self.download_error
        Path(filename).write_bytes(b"audio-bytes")

    def upload_file(
        self, filename: str, bucket: str, key: str, ExtraArgs: dict[str, str] | None = None
    ) -> None:
        del filename, bucket, key, ExtraArgs
        if self.upload_error is not None:
            raise self.upload_error

    def delete_object(self, *, Bucket: str, Key: str) -> None:
        del Bucket, Key
        if self.delete_error is not None:
            raise self.delete_error


def _client_error(code: str, status: int = 500) -> ClientError:
    return ClientError(
        {"Error": {"Code": code, "Message": code}, "ResponseMetadata": {"HTTPStatusCode": status}},
        "S3Op",
    )


# ---------------------------------------------------------------- InMemoryObjectStorage
def test_in_memory_storage_satisfies_protocol_and_round_trips(tmp_path: Path) -> None:
    storage: ObjectStorage = InMemoryObjectStorage(public_endpoint_url="http://cdn.test")
    assert isinstance(storage, InMemoryObjectStorage)

    presigned = storage.presign_upload(
        bucket="sonara-originals",
        key="originals/s1/v1/source.flac",
        content_type="audio/flac",
        max_size_bytes=12,
        expires_in=900,
    )
    assert presigned.method == "PUT"
    assert presigned.headers == {"Content-Type": "audio/flac"}
    assert presigned.url.startswith("http://cdn.test/sonara-originals/originals/s1/v1/source.flac?")
    assert storage.head(bucket="sonara-originals", key="originals/s1/v1/source.flac") is None

    source_file = tmp_path / "source.flac"
    source_file.write_bytes(b"hello-audio!")
    storage.upload_from_path(
        bucket="sonara-originals",
        key="originals/s1/v1/source.flac",
        path=str(source_file),
        content_type="audio/flac",
        cache_control="public, max-age=31536000, immutable",
    )

    info = storage.head(bucket="sonara-originals", key="originals/s1/v1/source.flac")
    assert info is not None
    assert info.size_bytes == 12
    assert info.content_type == "audio/flac"
    assert info.etag is not None

    dl_url = storage.presign_download(
        bucket="sonara-originals", key="originals/s1/v1/source.flac", expires_in=60
    )
    assert dl_url.startswith("http://cdn.test/sonara-originals/originals/s1/v1/source.flac?")

    dest_file = tmp_path / "nested" / "downloaded.flac"
    storage.download_to_path(
        bucket="sonara-originals", key="originals/s1/v1/source.flac", path=str(dest_file)
    )
    assert dest_file.read_bytes() == b"hello-audio!"
    assert storage.list_keys(bucket="sonara-originals", prefix="originals/s1/") == [
        "originals/s1/v1/source.flac"
    ]
    storage.delete(bucket="sonara-originals", key="originals/s1/v1/source.flac")
    assert storage.head(bucket="sonara-originals", key="originals/s1/v1/source.flac") is None
    storage.delete(bucket="sonara-originals", key="originals/s1/v1/source.flac")


def test_in_memory_storage_rejects_traversal_and_missing_downloads(tmp_path: Path) -> None:
    storage = InMemoryObjectStorage()
    with pytest.raises(ValueError):
        storage.presign_upload(
            bucket="sonara-originals",
            key="../escape.mp3",
            content_type="audio/mpeg",
            max_size_bytes=10,
            expires_in=60,
        )
    with pytest.raises(ValueError):
        storage.presign_upload(
            bucket="sonara-originals",
            key="originals/1/v1/source.mp3",
            content_type="audio/mpeg",
            max_size_bytes=0,
            expires_in=60,
        )
    with pytest.raises(NotFoundError) as missing:
        storage.download_to_path(
            bucket="sonara-originals",
            key="originals/missing/v1/source.mp3",
            path=str(tmp_path / "out.mp3"),
        )
    assert missing.value.code == "storage_object_not_found"


# ---------------------------------------------------------------- S3ObjectStorage (SigV4 + config)
def test_s3_presign_uses_public_endpoint_sigv4_path_style_and_signs_length() -> None:
    settings = Settings(
        s3_endpoint_url="http://minio:9000",
        s3_public_endpoint_url="http://localhost:9000",
        s3_region="us-east-1",
        s3_access_key_id="minioadmin",
        s3_secret_access_key="minioadmin",
        s3_force_path_style=True,
    )
    storage = S3ObjectStorage.from_settings(settings)

    upload = storage.presign_upload(
        bucket="sonara-originals",
        key="originals/song-1/v1/source.flac",
        content_type="audio/flac",
        max_size_bytes=2048,
        expires_in=900,
    )
    parsed = urlparse(upload.url)
    query = parse_qs(parsed.query)
    assert f"{parsed.scheme}://{parsed.netloc}" == "http://localhost:9000"
    assert parsed.path == "/sonara-originals/originals/song-1/v1/source.flac"
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    signed_headers = query["X-Amz-SignedHeaders"][0].split(";")
    assert set(signed_headers) >= {"content-length", "content-type", "host"}
    assert upload.headers == {"Content-Type": "audio/flac"}

    download_url = storage.presign_download(
        bucket="sonara-media",
        key="media/song-1/v1/aac/master.m3u8",
        expires_in=300,
    )
    dl_parsed = urlparse(download_url)
    assert f"{dl_parsed.scheme}://{dl_parsed.netloc}" == "http://localhost:9000"
    assert dl_parsed.path == "/sonara-media/media/song-1/v1/aac/master.m3u8"


def test_s3_error_mapping_and_head_not_found(tmp_path: Path) -> None:
    fake = FakeS3Client()
    storage = S3ObjectStorage(internal_client=fake, presign_client=fake)  # type: ignore[arg-type]

    info = storage.head(bucket="b", key="k/file.mp3")
    assert info is not None and info.etag == "abc123" and info.size_bytes == 42

    fake.existing_buckets.add("sonara-originals")
    storage.check_bucket(bucket="sonara-originals")
    fake.head_bucket_errors["sonara-media"] = EndpointConnectionError(
        endpoint_url="http://minio:9000"
    )
    with pytest.raises(StorageError):
        storage.check_bucket(bucket="sonara-media")

    fake.head_error = _client_error("NoSuchKey", 404)
    assert storage.head(bucket="b", key="k/file.mp3") is None

    fake.head_error = EndpointConnectionError(endpoint_url="http://minio:9000")
    with pytest.raises(StorageError) as err:
        storage.head(bucket="b", key="k/file.mp3")
    assert err.value.status_code == 503

    fake.download_error = _client_error("NoSuchKey", 404)
    with pytest.raises(NotFoundError) as nf:
        storage.download_to_path(bucket="b", key="k/file.mp3", path=str(tmp_path / "x.mp3"))
    assert nf.value.code == "storage_object_not_found"

    fake.upload_error = _client_error("AccessDenied", 403)
    src = tmp_path / "src.mp3"
    src.write_bytes(b"data")
    with pytest.raises(StorageError):
        storage.upload_from_path(
            bucket="b",
            key="k/file.mp3",
            path=str(src),
            content_type="audio/mpeg",
            cache_control=None,
        )

    fake.delete_error = _client_error("InternalError", 500)
    with pytest.raises(StorageError):
        storage.delete(bucket="b", key="k/file.mp3")


def test_ensure_private_buckets_is_idempotent_and_tolerates_minio_not_implemented() -> None:
    fake = FakeS3Client()
    fake.existing_buckets.add("sonara-media")
    fake.public_access_error = _client_error("NotImplemented", 501)

    ensure_private_buckets(fake, ["sonara-originals", "sonara-media"], region="eu-west-1")  # type: ignore[arg-type]
    assert len(fake.created_buckets) == 1
    assert fake.created_buckets[0]["Bucket"] == "sonara-originals"
    assert fake.created_buckets[0]["CreateBucketConfiguration"] == {
        "LocationConstraint": "eu-west-1"
    }
    assert fake.deleted_policies == ["sonara-originals", "sonara-media"]

    fake.head_bucket_errors["broken"] = EndpointConnectionError(endpoint_url="http://minio:9000")
    with pytest.raises(StorageError):
        ensure_private_buckets(fake, ["broken"])  # type: ignore[arg-type]


def test_get_object_storage_dependency_caches_and_supports_override() -> None:
    app = FastAPI()
    app.state.settings = Settings(app_env="test")

    @app.get("/check")
    def _check(storage: ObjectStorageDep) -> dict[str, str]:
        return {"type": type(storage).__name__}

    client = TestClient(app)
    assert client.get("/check").json() == {"type": "S3ObjectStorage"}
    assert isinstance(app.state.object_storage, S3ObjectStorage)

    fake = InMemoryObjectStorage()
    app.dependency_overrides[get_object_storage] = lambda: fake
    assert client.get("/check").json() == {"type": "InMemoryObjectStorage"}
