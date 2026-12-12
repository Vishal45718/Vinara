"""MinIO integration tests (run with `pytest -m storage`, skipped if MinIO is unreachable)."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings
from app.platform.storage import S3ObjectStorage, original_upload_key


def _minio_storage_or_skip() -> tuple[S3ObjectStorage, str, str]:
    settings = get_settings()
    storage = S3ObjectStorage.from_settings(settings)
    try:
        storage._client.list_buckets()
    except (ClientError, BotoCoreError) as exc:
        reason = f"MinIO/S3 not reachable at {settings.s3_endpoint_url}: {exc}"
        if os.environ.get("REQUIRE_STORAGE") == "1":
            pytest.fail(f"REQUIRE_STORAGE=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run storage tests")

    storage.ensure_buckets([settings.s3_bucket_originals, settings.s3_bucket_media])
    return storage, settings.s3_bucket_originals, settings.s3_bucket_media


@pytest.mark.storage
def test_minio_presigned_put_head_and_get_round_trip(tmp_path: Path) -> None:
    storage, originals_bucket, media_bucket = _minio_storage_or_skip()
    payload = b"ID3-test-audio-payload"
    key = original_upload_key(uuid4(), 1, "mp3")

    presigned = storage.presign_upload(
        bucket=originals_bucket,
        key=key,
        content_type="audio/mpeg",
        max_size_bytes=len(payload),
        expires_in=300,
    )
    put_resp = httpx.put(presigned.url, content=payload, headers=presigned.headers, timeout=10.0)
    assert put_resp.status_code in {200, 204}

    # Unsigned anonymous GET must be denied (buckets are private).
    settings = get_settings()
    anon_url = f"{settings.s3_public_endpoint_url.rstrip('/')}/{originals_bucket}/{key}"
    anon_resp = httpx.get(anon_url, timeout=10.0)
    assert anon_resp.status_code == 403

    # Mismatched length or content-type must be rejected by SigV4.
    bad_len = httpx.put(presigned.url, content=b"short", headers=presigned.headers, timeout=10.0)
    assert bad_len.status_code == 403

    info = storage.head(bucket=originals_bucket, key=key)
    assert info is not None
    assert info.size_bytes == len(payload)

    dl_url = storage.presign_download(bucket=originals_bucket, key=key, expires_in=300)
    get_resp = httpx.get(dl_url, timeout=10.0)
    assert get_resp.status_code == 200
    assert get_resp.content == payload

    downloaded = tmp_path / "downloaded.mp3"
    storage.download_to_path(bucket=originals_bucket, key=key, path=str(downloaded))
    assert downloaded.read_bytes() == payload

    # Upload from path to media bucket with immutable cache headers.
    media_key = f"media/{uuid4()}/v1/aac/128k/init.mp4"
    storage.upload_from_path(
        bucket=media_bucket,
        key=media_key,
        path=str(downloaded),
        content_type="video/mp4",
        cache_control="public, max-age=31536000, immutable",
    )
    media_info = storage.head(bucket=media_bucket, key=media_key)
    assert media_info is not None and media_info.size_bytes == len(payload)
