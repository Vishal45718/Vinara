"""PostgreSQL-backed tests for POST /api/v1/songs/{song_id}/upload-complete (T13)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_object_storage, get_processing_queue
from app.core.errors import StorageError
from app.db.enums import SongAssetStatus, SongStatus, UserRole
from app.modules.catalogue.models import Song
from app.modules.uploads.models import SongAsset
from app.modules.uploads.queue import InMemoryProcessingQueue
from app.modules.users.models import User
from app.platform.storage import InMemoryObjectStorage

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
UPLOAD_INIT = "/api/v1/songs/upload-init"
SONGS = "/api/v1/songs"
PASSWORD = "tangerine-orbit-47"
AUDIO_BYTES = b"ID3-valid-audio-payload"


@pytest.fixture
def upload_env(
    db_client: TestClient,
) -> Iterator[tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue]]:
    storage = InMemoryObjectStorage(public_endpoint_url="http://minio.test:9000")
    queue = InMemoryProcessingQueue()
    db_client.app.dependency_overrides[get_object_storage] = lambda: storage
    db_client.app.dependency_overrides[get_processing_queue] = lambda: queue
    try:
        yield db_client, storage, queue
    finally:
        db_client.app.dependency_overrides.pop(get_object_storage, None)
        db_client.app.dependency_overrides.pop(get_processing_queue, None)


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


def init_upload(
    client: TestClient,
    headers: dict[str, str],
    *,
    size_bytes: int = len(AUDIO_BYTES),
    song_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "file_name": "track.mp3",
        "content_type": "audio/mpeg",
        "size_bytes": size_bytes,
    }
    if song_id is None:
        payload["title"] = "Aurora"
    else:
        payload["song_id"] = song_id
    resp = client.post(UPLOAD_INIT, headers=headers, json=payload)
    assert resp.status_code == 201
    return resp.json()


def assert_error(response: Any, status_code: int, code: str) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


# ---------------------------------------------------------------- happy path & idempotency
def test_upload_complete_verifies_storage_transitions_state_and_enqueues_once(
    upload_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, storage, queue = upload_env
    headers, _, _ = register_artist(client, "uc-owner@example.test", "Nova")
    init_body = init_upload(client, headers)
    song_id = UUID(init_body["song_id"])
    asset_id = UUID(init_body["asset_id"])

    asset = db_session.get(SongAsset, asset_id)
    assert asset is not None
    storage.put_bytes(
        bucket=asset.bucket,
        key=asset.storage_key,
        data=AUDIO_BYTES,
        content_type="audio/mpeg",
    )

    sha256_upper = "F" * 64
    first = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id), "sha256": sha256_upper},
    )
    assert first.status_code == 202
    assert first.json() == {"song_id": str(song_id), "status": "PROCESSING"}
    assert queue.enqueued_asset_ids == [asset_id]

    db_session.refresh(asset)
    song = db_session.get(Song, song_id)
    assert song is not None
    assert asset.status is SongAssetStatus.UPLOADED
    assert asset.uploaded_at is not None
    assert asset.sha256 == "f" * 64
    assert song.status is SongStatus.PROCESSING

    # Idempotent repeat does not enqueue twice and succeeds with 202.
    repeat = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id), "sha256": "f" * 64},
    )
    assert repeat.status_code == 202
    assert repeat.json() == {"song_id": str(song_id), "status": "PROCESSING"}
    assert queue.enqueued_asset_ids == [asset_id]

    # Repeat without sha256 also succeeds idempotently.
    repeat_no_hash = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert repeat_no_hash.status_code == 202
    assert queue.enqueued_asset_ids == [asset_id]

    # Conflicting checksum on repeat is rejected.
    bad_repeat = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id), "sha256": "0" * 64},
    )
    assert_error(bad_repeat, 409, "checksum_mismatch")


def test_upload_complete_on_ready_song_reupload_keeps_song_ready(
    upload_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, storage, queue = upload_env
    headers, _, _ = register_artist(client, "uc-reup@example.test", "Reup")
    v1 = init_upload(client, headers)
    song_id = UUID(v1["song_id"])

    song = db_session.get(Song, song_id)
    v1_asset = db_session.get(SongAsset, UUID(v1["asset_id"]))
    assert song is not None and v1_asset is not None
    song.status = SongStatus.READY
    v1_asset.status = SongAssetStatus.VALIDATED
    db_session.flush()

    v2 = init_upload(client, headers, song_id=str(song_id))
    v2_asset_id = UUID(v2["asset_id"])
    v2_asset = db_session.get(SongAsset, v2_asset_id)
    assert v2_asset is not None
    storage.put_bytes(bucket=v2_asset.bucket, key=v2_asset.storage_key, data=AUDIO_BYTES)

    resp = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(v2_asset_id)},
    )
    assert resp.status_code == 202
    assert resp.json() == {"song_id": str(song_id), "status": "READY"}
    assert queue.enqueued_asset_ids == [v2_asset_id]

    # Repeat for v2 stays idempotent and does not re-enqueue.
    repeat = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(v2_asset_id)},
    )
    assert repeat.status_code == 202
    assert queue.enqueued_asset_ids == [v2_asset_id]


# ---------------------------------------------------------------- missing & mismatched objects
def test_upload_complete_missing_or_mismatched_object_returns_409_without_enqueueing(
    upload_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, storage, queue = upload_env
    headers, _, _ = register_artist(client, "uc-missing@example.test", "Missing")
    init_body = init_upload(client, headers)
    song_id = UUID(init_body["song_id"])
    asset_id = UUID(init_body["asset_id"])
    asset = db_session.get(SongAsset, asset_id)
    assert asset is not None

    # Object does not exist yet in storage -> 409 upload_missing.
    missing = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert_error(missing, 409, "upload_missing")
    assert queue.enqueued_asset_ids == []

    # Object exists with wrong size -> 409 upload_size_mismatch.
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=b"wrong-size")
    mismatch = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert_error(mismatch, 409, "upload_size_mismatch")
    assert queue.enqueued_asset_ids == []

    db_session.refresh(asset)
    assert asset.status is SongAssetStatus.PENDING_UPLOAD
    song = db_session.get(Song, song_id)
    assert song is not None and song.status is SongStatus.UPLOADING


# ---------------------------------------------------------------- illegal transitions
def test_upload_complete_rejects_illegal_song_and_asset_states(
    upload_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, storage, queue = upload_env
    headers, _, _ = register_artist(client, "uc-illegal@example.test", "Illegal")
    init_body = init_upload(client, headers)
    song_id = UUID(init_body["song_id"])
    asset_id = UUID(init_body["asset_id"])
    asset = db_session.get(SongAsset, asset_id)
    song = db_session.get(Song, song_id)
    assert asset is not None and song is not None
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=AUDIO_BYTES)

    # Rejected asset cannot complete.
    asset.status = SongAssetStatus.REJECTED
    db_session.flush()
    rejected = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert_error(rejected, 409, "invalid_state_transition")

    # Pending asset on a FAILED or PROCESSING song cannot transition via upload-complete.
    asset.status = SongAssetStatus.PENDING_UPLOAD
    for blocked_song_status in (SongStatus.PROCESSING, SongStatus.FAILED):
        song.status = blocked_song_status
        db_session.flush()
        resp = client.post(
            f"{SONGS}/{song_id}/upload-complete",
            headers=headers,
            json={"asset_id": str(asset_id)},
        )
        assert_error(resp, 409, "invalid_state_transition")
    assert queue.enqueued_asset_ids == []


# ---------------------------------------------------------------- RBAC, ownership, 404, 503
def test_upload_complete_enforces_rbac_ownership_and_asset_matching(
    upload_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, storage, queue = upload_env
    headers_a, _, _ = register_artist(client, "uc-a@example.test", "Artist A")
    headers_b, _, _ = register_artist(client, "uc-b@example.test", "Artist B")
    listener_headers, _ = register_user(client, "uc-l@example.test", "Listener")
    admin_headers, admin_id = register_user(client, "uc-adm@example.test", "Admin")
    admin = db_session.get(User, admin_id)
    assert admin is not None
    admin.role = UserRole.ADMIN
    db_session.flush()

    song_a = init_upload(client, headers_a)
    song_b = init_upload(client, headers_b)
    song_a_id = song_a["song_id"]
    asset_a_id = song_a["asset_id"]
    asset_b_id = song_b["asset_id"]

    assert_error(
        client.post(f"{SONGS}/{song_a_id}/upload-complete", json={"asset_id": asset_a_id}),
        401,
        "invalid_token",
    )
    assert_error(
        client.post(
            f"{SONGS}/{song_a_id}/upload-complete",
            headers=listener_headers,
            json={"asset_id": asset_a_id},
        ),
        403,
        "forbidden",
    )
    assert_error(
        client.post(
            f"{SONGS}/{song_a_id}/upload-complete",
            headers=admin_headers,
            json={"asset_id": asset_a_id},
        ),
        403,
        "forbidden",
    )
    assert_error(
        client.post(
            f"{SONGS}/{song_a_id}/upload-complete",
            headers=headers_b,
            json={"asset_id": asset_a_id},
        ),
        403,
        "forbidden",
    )

    # Asset from another song or unknown asset returns 404 asset_not_found.
    assert_error(
        client.post(
            f"{SONGS}/{song_a_id}/upload-complete",
            headers=headers_a,
            json={"asset_id": asset_b_id},
        ),
        404,
        "asset_not_found",
    )
    assert_error(
        client.post(
            f"{SONGS}/{song_a_id}/upload-complete",
            headers=headers_a,
            json={"asset_id": str(uuid4())},
        ),
        404,
        "asset_not_found",
    )

    # Soft-deleted or unknown song returns 404 song_not_found.
    assert_error(
        client.post(
            f"{SONGS}/{uuid4()}/upload-complete",
            headers=headers_a,
            json={"asset_id": asset_a_id},
        ),
        404,
        "song_not_found",
    )
    song_row = db_session.get(Song, UUID(song_a_id))
    assert song_row is not None
    song_row.deleted_at = datetime.now(UTC)
    db_session.flush()
    assert_error(
        client.post(
            f"{SONGS}/{song_a_id}/upload-complete",
            headers=headers_a,
            json={"asset_id": asset_a_id},
        ),
        404,
        "song_not_found",
    )
    assert storage.head(bucket="sonara-originals", key="originals/x/v1/source.mp3") is None
    assert queue.enqueued_asset_ids == []


def test_upload_complete_maps_storage_error_and_recovers_if_enqueue_fails(
    upload_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, storage, queue = upload_env
    headers, _, _ = register_artist(client, "uc-err@example.test", "Err")
    init_body = init_upload(client, headers)
    song_id = UUID(init_body["song_id"])
    asset_id = UUID(init_body["asset_id"])
    asset = db_session.get(SongAsset, asset_id)
    assert asset is not None

    original_head = storage.head

    def _head_boom(**_kwargs: Any) -> Any:
        raise StorageError("S3 unreachable")

    storage.head = _head_boom  # type: ignore[method-assign]
    resp = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert_error(resp, 503, "storage_unavailable")
    storage.head = original_head  # type: ignore[method-assign]

    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=AUDIO_BYTES)

    def _queue_boom(_asset_id: UUID) -> None:
        raise StorageError("Broker unavailable")

    queue.enqueue_process_upload = _queue_boom  # type: ignore[method-assign]
    q_resp = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert_error(q_resp, 503, "storage_unavailable")

    db_session.refresh(asset)
    song = db_session.get(Song, song_id)
    assert song is not None
    assert asset.status is SongAssetStatus.PENDING_UPLOAD
    assert song.status is SongStatus.UPLOADING
