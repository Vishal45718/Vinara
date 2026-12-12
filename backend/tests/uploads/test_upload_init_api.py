"""PostgreSQL-backed API and storage integration tests for POST /songs/upload-init (T12)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_object_storage
from app.core.config import get_settings
from app.core.errors import StorageError
from app.db.enums import SongArtistRole, SongAssetStatus, SongStatus, UserRole
from app.modules.catalogue.models import Song, SongArtist
from app.modules.uploads.models import SongAsset
from app.modules.users.models import User
from app.platform.storage import InMemoryObjectStorage, S3ObjectStorage

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
ALBUMS = "/api/v1/albums"
UPLOAD_INIT = "/api/v1/songs/upload-init"
SONGS = "/api/v1/songs"
PASSWORD = "tangerine-orbit-47"
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


@pytest.fixture
def upload_client(db_client: TestClient) -> Iterator[tuple[TestClient, InMemoryObjectStorage]]:
    storage = InMemoryObjectStorage(public_endpoint_url="http://minio.test:9000")
    db_client.app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        yield db_client, storage
    finally:
        db_client.app.dependency_overrides.pop(get_object_storage, None)


def register_user(client: TestClient, email: str, name: str) -> tuple[dict[str, str], UUID]:
    response = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert response.status_code == 201
    data = response.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, UUID(data["user"]["id"])


def register_artist(client: TestClient, email: str, name: str) -> tuple[dict[str, str], UUID, UUID]:
    headers, user_id = register_user(client, email, name)
    response = client.post(ARTISTS_ME, headers=headers, json={"name": name})
    assert response.status_code == 201
    return headers, user_id, UUID(response.json()["id"])


def assert_error(response: Any, status_code: int, code: str) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


# ---------------------------------------------------------------- happy path & persistence
def test_upload_init_creates_draft_song_pending_asset_and_presigned_put(
    upload_client: tuple[TestClient, InMemoryObjectStorage], db_session: Session
) -> None:
    client, storage = upload_client
    headers, user_id, artist_id = register_artist(client, "up-owner@example.test", "Nova")

    response = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Aurora",
            "genre": "electronic",
            "explicit": True,
            "file_name": "../../evil/path/aurora.exe",
            "content_type": "AUDIO/FLAC",
            "size_bytes": 28_311_552,
        },
    )
    assert response.status_code == 201
    body = response.json()
    song_id = UUID(body["song_id"])
    asset_id = UUID(body["asset_id"])

    assert body["version"] == 1
    assert body["status"] == "UPLOADING"
    assert body["upload"]["method"] == "PUT"
    assert body["upload"]["headers"] == {"Content-Type": "audio/flac"}
    expected_key = f"originals/{song_id}/v1/source.flac"
    assert expected_key in body["upload"]["url"]
    assert "evil" not in body["upload"]["url"]
    assert datetime.fromisoformat(body["upload"]["expires_at"]) > datetime.now(UTC)

    song = db_session.get(Song, song_id)
    assert song is not None
    assert song.status is SongStatus.UPLOADING
    assert song.uploader_user_id == user_id
    assert song.active_asset_id is None

    credit = db_session.scalars(select(SongArtist).where(SongArtist.song_id == song_id)).one()
    assert credit.artist_id == artist_id
    assert credit.role is SongArtistRole.PRIMARY

    asset = db_session.get(SongAsset, asset_id)
    assert asset is not None
    assert asset.song_id == song_id
    assert asset.version == 1
    assert asset.bucket == "sonara-originals"
    assert asset.storage_key == expected_key
    assert asset.content_type == "audio/flac"
    assert asset.size_bytes == 28_311_552
    assert asset.status is SongAssetStatus.PENDING_UPLOAD

    assert len(storage.presigned_uploads) == 1
    assert storage.presigned_uploads[0].max_size_bytes == 28_311_552
    assert storage.presigned_uploads[0].content_type == "audio/flac"


def test_upload_init_reupload_increments_version_and_preserves_ready_song(
    upload_client: tuple[TestClient, InMemoryObjectStorage], db_session: Session
) -> None:
    client, _storage = upload_client
    headers, _user_id, _artist_id = register_artist(client, "reup@example.test", "Reupload")

    first = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Skyline",
            "file_name": "skyline.flac",
            "content_type": "audio/flac",
            "size_bytes": 1000,
        },
    )
    assert first.status_code == 201
    song_id = UUID(first.json()["song_id"])

    # Simulate an existing READY song before re-uploading v2.
    song = db_session.get(Song, song_id)
    assert song is not None
    song.status = SongStatus.READY
    db_session.flush()

    second = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "song_id": str(song_id),
            "file_name": "skyline-remaster.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 2000,
        },
    )
    assert second.status_code == 201
    s_body = second.json()
    assert s_body["song_id"] == str(song_id)
    assert s_body["version"] == 2
    assert s_body["status"] == "READY"
    assert f"originals/{song_id}/v2/source.mp3" in s_body["upload"]["url"]

    db_session.refresh(song)
    assert song.status is SongStatus.READY
    assets = list(
        db_session.scalars(
            select(SongAsset).where(SongAsset.song_id == song_id).order_by(SongAsset.version)
        ).all()
    )
    assert [(a.version, a.status, a.content_type) for a in assets] == [
        (1, SongAssetStatus.PENDING_UPLOAD, "audio/flac"),
        (2, SongAssetStatus.PENDING_UPLOAD, "audio/mpeg"),
    ]


# ---------------------------------------------------------------- RBAC & ownership
def test_upload_init_requires_artist_role(
    upload_client: tuple[TestClient, InMemoryObjectStorage], db_session: Session
) -> None:
    client, _ = upload_client
    payload = {
        "title": "Track",
        "file_name": "track.mp3",
        "content_type": "audio/mpeg",
        "size_bytes": 1024,
    }
    assert_error(client.post(UPLOAD_INIT, json=payload), 401, "invalid_token")

    listener_headers, _ = register_user(client, "up-listener@example.test", "Listener")
    assert_error(client.post(UPLOAD_INIT, headers=listener_headers, json=payload), 403, "forbidden")

    admin_headers, admin_id = register_user(client, "up-admin@example.test", "Admin")
    admin = db_session.get(User, admin_id)
    assert admin is not None
    admin.role = UserRole.ADMIN
    db_session.flush()
    assert_error(client.post(UPLOAD_INIT, headers=admin_headers, json=payload), 403, "forbidden")


def test_upload_init_enforces_song_and_album_ownership_and_track_conflicts(
    upload_client: tuple[TestClient, InMemoryObjectStorage], db_session: Session
) -> None:
    client, _ = upload_client
    headers_a, _, _ = register_artist(client, "up-a@example.test", "Artist A")
    headers_b, _, _ = register_artist(client, "up-b@example.test", "Artist B")

    album_a = client.post(ALBUMS, headers=headers_a, json={"title": "Album A"})
    assert album_a.status_code == 201
    album_a_id = album_a.json()["id"]

    # Artist B cannot create a song in Artist A's album.
    foreign_album = client.post(
        UPLOAD_INIT,
        headers=headers_b,
        json={
            "title": "Foreign",
            "album_id": album_a_id,
            "file_name": "a.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
    )
    assert_error(foreign_album, 403, "forbidden")

    # Create song for Artist A on album track 1.
    created = client.post(
        UPLOAD_INIT,
        headers=headers_a,
        json={
            "title": "Track 1",
            "album_id": album_a_id,
            "track_number": 1,
            "file_name": "t1.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
    )
    assert created.status_code == 201
    song_a_id = created.json()["song_id"]

    # Duplicate track slot fails cleanly with 409 without creating a second asset.
    dup_track = client.post(
        UPLOAD_INIT,
        headers=headers_a,
        json={
            "title": "Track 1 Dup",
            "album_id": album_a_id,
            "track_number": 1,
            "file_name": "t1d.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
    )
    assert_error(dup_track, 409, "track_conflict")

    # Artist B cannot re-upload a version onto Artist A's song.
    foreign_reupload = client.post(
        UPLOAD_INIT,
        headers=headers_b,
        json={
            "song_id": song_a_id,
            "file_name": "hijack.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
    )
    assert_error(foreign_reupload, 403, "forbidden")

    # Unknown or soft-deleted song_id returns 404.
    assert_error(
        client.post(
            UPLOAD_INIT,
            headers=headers_a,
            json={
                "song_id": str(uuid4()),
                "file_name": "missing.mp3",
                "content_type": "audio/mpeg",
                "size_bytes": 1024,
            },
        ),
        404,
        "song_not_found",
    )
    assert client.delete(f"{SONGS}/{song_a_id}", headers=headers_a).status_code == 204
    assert_error(
        client.post(
            UPLOAD_INIT,
            headers=headers_a,
            json={
                "song_id": song_a_id,
                "file_name": "deleted.mp3",
                "content_type": "audio/mpeg",
                "size_bytes": 1024,
            },
        ),
        404,
        "song_not_found",
    )
    assert db_session.scalar(select(func.count()).select_from(SongAsset)) == 1


# ---------------------------------------------------------------- size, type & rollback
def test_upload_init_validates_size_boundary_and_rejects_oversize_or_unsupported(
    upload_client: tuple[TestClient, InMemoryObjectStorage], db_session: Session
) -> None:
    client, _ = upload_client
    headers, _, _ = register_artist(client, "up-limits@example.test", "Limits")

    exact_limit = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Exact 200MB",
            "file_name": "exact.wav",
            "content_type": "audio/wav",
            "size_bytes": MAX_UPLOAD_BYTES,
        },
    )
    assert exact_limit.status_code == 201

    oversize = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Too Big",
            "file_name": "big.wav",
            "content_type": "audio/wav",
            "size_bytes": MAX_UPLOAD_BYTES + 1,
        },
    )
    assert_error(oversize, 400, "file_too_large")

    unsupported = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Video",
            "file_name": "clip.mp4",
            "content_type": "video/mp4",
            "size_bytes": 4096,
        },
    )
    assert_error(unsupported, 400, "unsupported_type")

    assert db_session.scalar(select(func.count()).select_from(Song)) == 1
    assert db_session.scalar(select(func.count()).select_from(SongAsset)) == 1


def test_storage_failure_during_presign_rolls_back_song_and_asset(
    upload_client: tuple[TestClient, InMemoryObjectStorage], db_session: Session
) -> None:
    client, storage = upload_client
    headers, _, _ = register_artist(client, "up-rollback@example.test", "Rollback")

    def _boom(**_kwargs: Any) -> Any:
        raise StorageError("MinIO down")

    storage.presign_upload = _boom  # type: ignore[method-assign]
    resp = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Atomic Check",
            "file_name": "atomic.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
    )
    assert_error(resp, 503, "storage_unavailable")
    assert db_session.scalar(select(func.count()).select_from(Song)) == 0
    assert db_session.scalar(select(func.count()).select_from(SongAsset)) == 0


# ---------------------------------------------------------------- MinIO integration (storage)
@pytest.mark.storage
def test_upload_init_round_trips_against_minio(db_client: TestClient) -> None:
    settings = get_settings()
    s3_storage = S3ObjectStorage.from_settings(settings)
    try:
        s3_storage._client.list_buckets()
    except (ClientError, BotoCoreError) as exc:
        reason = f"MinIO/S3 not reachable at {settings.s3_endpoint_url}: {exc}"
        if os.environ.get("REQUIRE_STORAGE") == "1":
            pytest.fail(f"REQUIRE_STORAGE=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run storage tests")

    s3_storage.ensure_buckets([settings.s3_bucket_originals, settings.s3_bucket_media])
    headers, _, _ = register_artist(db_client, "up-minio@example.test", "MinIO Artist")

    audio_bytes = b"ID3-minio-upload-init-bytes"
    init_resp = db_client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "MinIO Track",
            "file_name": "track.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": len(audio_bytes),
        },
    )
    assert init_resp.status_code == 201
    upload_spec = init_resp.json()["upload"]
    put_resp = httpx.put(
        upload_spec["url"],
        content=audio_bytes,
        headers=upload_spec["headers"],
        timeout=10.0,
    )
    assert put_resp.status_code in {200, 204}
