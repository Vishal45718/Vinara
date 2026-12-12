"""Unit, real-FFmpeg, PostgreSQL, Redis/Celery, and MinIO tests for T17."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import redis
from botocore.exceptions import BotoCoreError, ClientError
from celery.exceptions import SoftTimeLimitExceeded
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_object_storage, get_processing_queue
from app.core.config import get_settings
from app.core.errors import QueueError, StorageError
from app.db.enums import (
    SongAssetStatus,
    SongStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
    UserRole,
)
from app.modules.catalogue.models import Song
from app.modules.uploads.cleanup import cleanup_abandoned_uploads
from app.modules.uploads.manifest import (
    AAC_LC_CODECS,
    FMP4_MEDIA_CONTENT_TYPE,
    IMMUTABLE_MEDIA_CACHE_CONTROL,
    PLAYLIST_CACHE_CONTROL,
    PLAYLIST_CONTENT_TYPE,
    ManifestVariant,
    build_manifest_variant,
    render_master_playlist,
    write_master_playlist,
)
from app.modules.uploads.models import SongAsset, SongVariant
from app.modules.uploads.probe import AudioProbeResult, probe_audio_file
from app.modules.uploads.processing import process_uploaded_asset
from app.modules.uploads.publish import (
    UploadedVariantSpec,
    mark_asset_processing_failed,
    publish_asset_renditions,
)
from app.modules.uploads.queue import CeleryProcessingQueue, InMemoryProcessingQueue
from app.modules.uploads.repository import SongAssetRepository, SongVariantRepository
from app.modules.uploads.transcode import TranscodeError, transcode_hls_aac
from app.modules.users.models import User
from app.platform.storage import InMemoryObjectStorage, S3ObjectStorage
from app.worker.celery_app import celery_app, task_session
from app.worker.queues import (
    CLEANUP_ABANDONED_UPLOADS_TASK_NAME,
    PROCESS_UPLOAD_TASK_NAME,
    QUEUE_DEFAULT,
    QUEUE_TRANSCODE,
)
from app.worker.tasks import cleanup_abandoned_uploads_task, process_upload
from tests.support.factories import (
    credit,
    make_album,
    make_artist,
    make_song,
    make_song_asset,
    make_song_variant,
    make_user,
)

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
ALBUMS = "/api/v1/albums"
UPLOAD_INIT = "/api/v1/songs/upload-init"
SONGS = "/api/v1/songs"
PASSWORD = "tangerine-orbit-47"


def _require_ffmpeg() -> str:
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed; install FFmpeg >= 6.0 to run T17 tests")
    return ffmpeg_bin


def _generate_flac_sine(target: Path, *, duration_s: float = 2.0) -> bytes:
    ffmpeg_bin = _require_ffmpeg()
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration_s}",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-c:a",
        "flac",
        str(target),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)  # noqa: S603
    assert proc.returncode == 0, proc.stderr
    return target.read_bytes()


def _redis_or_skip() -> redis.Redis[bytes]:
    settings = get_settings()
    client = redis.Redis.from_url(settings.celery_broker_url, socket_connect_timeout=1.0)
    try:
        client.ping()
    except redis.RedisError as exc:
        reason = f"Redis not reachable at {settings.celery_broker_url}: {exc}"
        if os.environ.get("REQUIRE_REDIS") == "1":
            pytest.fail(f"REQUIRE_REDIS=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run Redis tests")
    return client


def _register_artist(
    client: TestClient, email: str, name: str
) -> tuple[dict[str, str], UUID, UUID]:
    reg = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert reg.status_code == 201
    data = reg.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    artist = client.post(ARTISTS_ME, headers=headers, json={"name": name})
    assert artist.status_code == 201
    return headers, UUID(data["user"]["id"]), UUID(artist.json()["id"])


def _assert_error(resp: Any, status_code: int, code: str) -> None:
    assert resp.status_code == status_code
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code


@pytest.fixture
def api_env(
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


# ---------------------------------------------------------------- unit: master manifest
def test_render_master_playlist_orders_variants_and_validates_inputs() -> None:
    manifest = render_master_playlist(
        [
            ManifestVariant(
                bitrate_kbps=320,
                playlist_uri="320k/index.m3u8",
                bandwidth_bps=340_000,
                average_bandwidth_bps=320_000,
            ),
            ManifestVariant(
                bitrate_kbps=64,
                playlist_uri="64k/index.m3u8",
                bandwidth_bps=70_000,
                average_bandwidth_bps=64_000,
            ),
            ManifestVariant(
                bitrate_kbps=128,
                playlist_uri="128k/index.m3u8",
                bandwidth_bps=136_000,
                average_bandwidth_bps=128_000,
            ),
        ]
    )
    lines = manifest.strip().splitlines()
    assert lines[0] == "#EXTM3U"
    assert lines[1] == "#EXT-X-VERSION:7"
    assert lines[2] == "#EXT-X-INDEPENDENT-SEGMENTS"
    assert lines[3] == (
        f'#EXT-X-STREAM-INF:BANDWIDTH=70000,AVERAGE-BANDWIDTH=64000,CODECS="{AAC_LC_CODECS}"'
    )
    assert lines[4] == "64k/index.m3u8"
    assert lines[6] == "128k/index.m3u8"
    assert lines[8] == "320k/index.m3u8"

    with pytest.raises(ValueError, match="At least one"):
        render_master_playlist([])
    with pytest.raises(ValueError, match="traversal|relative"):
        render_master_playlist(
            [
                ManifestVariant(
                    bitrate_kbps=128,
                    playlist_uri="../escape/index.m3u8",
                    bandwidth_bps=130_000,
                    average_bandwidth_bps=128_000,
                )
            ]
        )
    with pytest.raises(ValueError, match="Duplicate"):
        render_master_playlist(
            [
                ManifestVariant(64, "64k/index.m3u8", 64_000, 64_000),
                ManifestVariant(128, "64k/index.m3u8", 128_000, 128_000),
            ]
        )
    with pytest.raises(ValueError, match="BANDWIDTH"):
        render_master_playlist([ManifestVariant(128, "128k/index.m3u8", 100_000, 128_000)])


def test_build_manifest_variant_and_write_master_playlist_with_real_ffmpeg(tmp_path: Path) -> None:
    src = tmp_path / "source.flac"
    _generate_flac_sine(src, duration_s=7.0)
    probe = probe_audio_file(src)
    hls_dir = tmp_path / "hls"
    renditions = transcode_hls_aac(src, hls_dir, probe)

    master_path = write_master_playlist(hls_dir, renditions)
    assert master_path == hls_dir / "master.m3u8"
    content = master_path.read_text(encoding="utf-8")
    for rendition in renditions:
        mv = build_manifest_variant(rendition)
        assert mv.bandwidth_bps >= mv.average_bandwidth_bps > 0
        assert f"{rendition.bitrate_kbps}k/index.m3u8" in content
        assert f'CODECS="{AAC_LC_CODECS}"' in content


# ---------------------------------------------------------------- DB schema & constraints
def test_song_variants_constraints_uniqueness_and_cascades(db_session: Session) -> None:
    user = make_user(db_session)
    song = make_song(db_session, user)
    asset = make_song_asset(db_session, song)
    variant = make_song_variant(db_session, asset, bitrate_kbps=128)
    assert variant.status is SongVariantStatus.READY

    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_song_variant(db_session, asset, bitrate_kbps=128)

    for bad_col in (
        {"bitrate_kbps": 0},
        {"bitrate_kbps": 320, "size_bytes": 0},
        {"bitrate_kbps": 320, "duration_ms": 0},
        {"bitrate_kbps": 320, "segment_count": 0},
    ):
        with pytest.raises(IntegrityError), db_session.begin_nested():
            make_song_variant(db_session, asset, **bad_col)

    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(
            text("UPDATE song_variants SET status = 'BROKEN' WHERE id = :id"),
            {"id": variant.id},
        )

    db_session.delete(asset)
    db_session.flush()
    assert SongVariantRepository(db_session).list_for_song(song.id) == []


# ---------------------------------------------------------------- E2E pipeline & idempotency
def test_end_to_end_upload_complete_transcode_publish_and_idempotent_rerun(
    api_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
    tmp_path: Path,
) -> None:
    client, storage, queue = api_env
    audio_bytes = _generate_flac_sine(tmp_path / "aurora.flac", duration_s=2.0)
    headers, _user_id, _artist_id = _register_artist(client, "t17-e2e@example.test", "Nova")

    init_resp = client.post(
        UPLOAD_INIT,
        headers=headers,
        json={
            "title": "Aurora",
            "file_name": "aurora.flac",
            "content_type": "audio/flac",
            "size_bytes": len(audio_bytes),
        },
    )
    assert init_resp.status_code == 201
    song_id = UUID(init_resp.json()["song_id"])
    asset_id = UUID(init_resp.json()["asset_id"])
    asset = db_session.get(SongAsset, asset_id)
    assert asset is not None

    # Public read is 404 while UPLOADING / PROCESSING.
    assert client.get(f"{SONGS}/{song_id}").status_code == 404

    storage.put_bytes(
        bucket=asset.bucket,
        key=asset.storage_key,
        data=audio_bytes,
        content_type="audio/flac",
    )
    complete_resp = client.post(
        f"{SONGS}/{song_id}/upload-complete",
        headers=headers,
        json={"asset_id": str(asset_id)},
    )
    assert complete_resp.status_code == 202
    assert complete_resp.json() == {"song_id": str(song_id), "status": "PROCESSING"}
    assert queue.enqueued_asset_ids == [asset_id]

    outcome = process_uploaded_asset(db_session, storage, asset_id)
    assert outcome["status"] == "ready"
    assert outcome["variant_count"] == "3"

    db_session.refresh(asset)
    song = db_session.get(Song, song_id)
    assert song is not None
    assert song.status is SongStatus.READY
    assert song.status_reason is None
    assert song.active_asset_id == asset.id
    assert song.duration_ms is not None and 1800 <= song.duration_ms <= 2200
    assert asset.status is SongAssetStatus.VALIDATED
    assert asset.master_manifest_key == f"media/{song_id}/v1/aac/master.m3u8"

    # Original audio untouched byte-for-byte.
    assert storage.get_bytes(bucket=asset.bucket, key=asset.storage_key) == audio_bytes

    # Media objects uploaded with expected content types & cache headers.
    master_obj = storage.get_object(bucket="sonara-media", key=asset.master_manifest_key)
    assert master_obj is not None
    assert master_obj.content_type == PLAYLIST_CONTENT_TYPE
    assert master_obj.cache_control == PLAYLIST_CACHE_CONTROL
    master_text = master_obj.data.decode("utf-8")
    assert "64k/index.m3u8" in master_text
    assert "128k/index.m3u8" in master_text
    assert "320k/index.m3u8" in master_text

    variants = SongVariantRepository(db_session).list_for_asset(asset_id)
    assert [(v.bitrate_kbps, v.status, v.codec, v.container) for v in variants] == [
        (64, SongVariantStatus.READY, SongVariantCodec.AAC, SongVariantContainer.HLS_FMP4),
        (128, SongVariantStatus.READY, SongVariantCodec.AAC, SongVariantContainer.HLS_FMP4),
        (320, SongVariantStatus.READY, SongVariantCodec.AAC, SongVariantContainer.HLS_FMP4),
    ]
    for variant in variants:
        assert variant.size_bytes and variant.size_bytes > 0
        assert variant.duration_ms and 1800 <= variant.duration_ms <= 2200
        assert variant.segment_count and variant.segment_count >= 1
        playlist_obj = storage.get_object(bucket=variant.bucket, key=variant.playlist_key)
        assert playlist_obj is not None
        assert playlist_obj.cache_control == PLAYLIST_CACHE_CONTROL
        init_obj = storage.get_object(
            bucket=variant.bucket, key=f"{variant.segment_prefix}/init.mp4"
        )
        seg_obj = storage.get_object(
            bucket=variant.bucket, key=f"{variant.segment_prefix}/seg_00000.m4s"
        )
        assert init_obj is not None and init_obj.cache_control == IMMUTABLE_MEDIA_CACHE_CONTROL
        assert init_obj.content_type == FMP4_MEDIA_CONTENT_TYPE
        assert seg_obj is not None and seg_obj.cache_control == IMMUTABLE_MEDIA_CACHE_CONTROL

    # Public catalogue GET now succeeds!
    pub_resp = client.get(f"{SONGS}/{song_id}")
    assert pub_resp.status_code == 200
    assert pub_resp.json()["duration_ms"] == song.duration_ms

    # Idempotent re-run creates no duplicates.
    rerun = process_uploaded_asset(db_session, storage, asset_id)
    assert rerun == {"asset_id": str(asset_id), "status": "already_ready"}
    assert len(SongVariantRepository(db_session).list_for_asset(asset_id)) == 3

    # Direct idempotent publish call also creates no duplicates.
    probe = AudioProbeResult("flac", "flac", song.duration_ms, None, 44100, 2, {"codec": "flac"})
    specs = [
        UploadedVariantSpec(
            codec=v.codec,
            bitrate_kbps=v.bitrate_kbps,
            container=v.container,
            bucket=v.bucket,
            playlist_key=v.playlist_key,
            segment_prefix=v.segment_prefix,
            size_bytes=v.size_bytes or 1,
            duration_ms=v.duration_ms or 1,
            segment_count=v.segment_count or 1,
        )
        for v in variants
    ]
    republish = publish_asset_renditions(
        db_session,
        asset_id=asset_id,
        master_manifest_key=asset.master_manifest_key,
        probe=probe,
        variants=specs,
    )
    assert republish["status"] == "already_ready"
    assert db_session.scalar(select(func.count()).select_from(SongVariant)) == 3


# ---------------------------------------------------------------- versioning & atomicity
def test_reupload_version_switches_active_asset_only_on_success_and_never_downgrades(
    db_session: Session, tmp_path: Path
) -> None:
    audio_bytes = _generate_flac_sine(tmp_path / "v2.flac", duration_s=1.5)
    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    v1 = make_song_asset(
        db_session,
        song,
        version=1,
        storage_key=f"originals/{song.id}/v1/source.flac",
        size_bytes=len(audio_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(bucket=v1.bucket, key=v1.storage_key, data=audio_bytes)
    assert process_uploaded_asset(db_session, storage, v1.id)["status"] == "ready"
    db_session.refresh(song)
    assert song.active_asset_id == v1.id

    # v2 transcode fails -> song stays READY on v1; failed variant recorded for v2.
    v2 = make_song_asset(
        db_session,
        song,
        version=2,
        storage_key=f"originals/{song.id}/v2/source.flac",
        size_bytes=len(audio_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage.put_bytes(bucket=v2.bucket, key=v2.storage_key, data=audio_bytes)

    def _boom(_src: Path, _out: Path, _probe: AudioProbeResult) -> list[Any]:
        raise TranscodeError("Audio transcoding failed.", bitrate_kbps=128)

    fail_outcome = process_uploaded_asset(db_session, storage, v2.id, transcoder=_boom)
    assert fail_outcome["status"] == "rejected"
    db_session.refresh(song)
    db_session.refresh(v2)
    assert song.status is SongStatus.READY
    assert song.active_asset_id == v1.id
    assert v2.status is SongAssetStatus.REJECTED
    v2_variants = SongVariantRepository(db_session).list_for_asset(v2.id)
    assert len(v2_variants) == 1
    assert v2_variants[0].status is SongVariantStatus.FAILED
    assert v2_variants[0].bitrate_kbps == 128
    assert v2_variants[0].error == "Audio transcoding failed."

    # v3 succeeds -> switches active_asset_id to v3 while v1 objects stay intact.
    v3 = make_song_asset(
        db_session,
        song,
        version=3,
        storage_key=f"originals/{song.id}/v3/source.flac",
        size_bytes=len(audio_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage.put_bytes(bucket=v3.bucket, key=v3.storage_key, data=audio_bytes)
    assert process_uploaded_asset(db_session, storage, v3.id)["status"] == "ready"
    db_session.refresh(song)
    assert song.active_asset_id == v3.id
    assert (
        storage.head(bucket="sonara-media", key=f"media/{song.id}/v1/aac/master.m3u8") is not None
    )

    # Re-publishing lower version v1 while v3 is active must not downgrade active_asset_id.
    v1_row = db_session.get(SongAsset, v1.id)
    assert v1_row is not None
    v1_row.status = SongAssetStatus.UPLOADED
    db_session.flush()
    probe = AudioProbeResult("flac", "flac", 1500, None, 44100, 2, {"codec": "flac"})
    res = publish_asset_renditions(
        db_session,
        asset_id=v1_row.id,
        master_manifest_key=f"media/{song.id}/v1/aac/master.m3u8",
        probe=probe,
        variants=[
            UploadedVariantSpec(
                codec=SongVariantCodec.AAC,
                bitrate_kbps=64,
                container=SongVariantContainer.HLS_FMP4,
                bucket="sonara-media",
                playlist_key=f"media/{song.id}/v1/aac/64k/index.m3u8",
                segment_prefix=f"media/{song.id}/v1/aac/64k",
                size_bytes=5000,
                duration_ms=1500,
                segment_count=1,
            )
        ],
    )
    assert res["status"] == "ready"
    db_session.refresh(song)
    assert song.active_asset_id == v3.id


def test_transient_upload_error_propagates_and_cleans_temp_dir(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_bytes = _generate_flac_sine(tmp_path / "transient.flac", duration_s=1.0)
    scratch_root = tmp_path / "worker-tmp"
    scratch_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_root))

    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    asset = make_song_asset(
        db_session,
        song,
        storage_key=f"originals/{song.id}/v1/source.flac",
        size_bytes=len(audio_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=audio_bytes)

    def _upload_boom(**_kwargs: Any) -> None:
        raise StorageError("S3 write timeout")

    storage.upload_from_path = _upload_boom  # type: ignore[method-assign]
    with pytest.raises(StorageError):
        process_uploaded_asset(db_session, storage, asset.id)

    db_session.refresh(song)
    db_session.refresh(asset)
    assert song.status is SongStatus.PROCESSING
    assert asset.status is SongAssetStatus.UPLOADED
    assert SongVariantRepository(db_session).list_for_asset(asset.id) == []
    assert list(scratch_root.iterdir()) == []


def test_permanent_transcode_error_on_v1_marks_song_failed_with_safe_reason(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_bytes = _generate_flac_sine(tmp_path / "perm-fail.flac", duration_s=1.0)
    scratch_root = tmp_path / "worker-tmp-perm"
    scratch_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_root))

    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    asset = make_song_asset(
        db_session,
        song,
        storage_key=f"originals/{song.id}/v1/source.flac",
        size_bytes=len(audio_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=audio_bytes)

    def _transcode_boom(_src: Path, _out: Path, _probe: AudioProbeResult) -> list[Any]:
        raise TranscodeError("Audio transcoding timed out.", bitrate_kbps=320)

    outcome = process_uploaded_asset(db_session, storage, asset.id, transcoder=_transcode_boom)
    assert outcome["status"] == "rejected"
    db_session.refresh(song)
    db_session.refresh(asset)
    assert song.status is SongStatus.FAILED
    assert song.status_reason == "Audio transcoding timed out."
    assert song.active_asset_id is None
    assert asset.status is SongAssetStatus.REJECTED
    assert asset.probe is not None and asset.probe["codec"] == "flac"
    assert list(scratch_root.iterdir()) == []
    variants = SongVariantRepository(db_session).list_for_asset(asset.id)
    assert len(variants) == 1
    assert variants[0].status is SongVariantStatus.FAILED
    assert variants[0].bitrate_kbps == 320
    assert variants[0].error == "Audio transcoding timed out."


def test_cleanup_storage_error_rolls_back_db_deletions(db_session: Session) -> None:
    storage = InMemoryObjectStorage()
    now = datetime.now(UTC)
    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.UPLOADING)
    asset = make_song_asset(
        db_session,
        song,
        status=SongAssetStatus.PENDING_UPLOAD,
        created_at=now - timedelta(hours=30),
    )
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=b"stale")
    db_session.flush()

    def _delete_boom(**_kwargs: Any) -> None:
        raise StorageError("MinIO unavailable")

    storage.delete = _delete_boom  # type: ignore[method-assign]
    with pytest.raises(StorageError), db_session.begin_nested():
        cleanup_abandoned_uploads(db_session, storage, max_age_hours=24, now=now)

    assert db_session.get(SongAsset, asset.id) is not None
    assert db_session.get(Song, song.id) is not None


def test_publish_db_failure_rolls_back_atomically(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    asset = make_song_asset(db_session, song, status=SongAssetStatus.UPLOADED)
    probe = AudioProbeResult("flac", "flac", 1500, None, 44100, 2, {"codec": "flac"})
    specs = [
        UploadedVariantSpec(
            codec=SongVariantCodec.AAC,
            bitrate_kbps=64,
            container=SongVariantContainer.HLS_FMP4,
            bucket="sonara-media",
            playlist_key=f"media/{song.id}/v1/aac/64k/index.m3u8",
            segment_prefix=f"media/{song.id}/v1/aac/64k",
            size_bytes=5000,
            duration_ms=1500,
            segment_count=1,
        )
    ]

    def _boom(*_args: Any, **_kwargs: Any) -> Song:
        raise RuntimeError("DB failure during publish")

    monkeypatch.setattr("app.modules.uploads.publish.CatalogueService.publish_ready_song", _boom)
    with pytest.raises(RuntimeError), db_session.begin_nested():
        publish_asset_renditions(
            db_session,
            asset_id=asset.id,
            master_manifest_key=f"media/{song.id}/v1/aac/master.m3u8",
            probe=probe,
            variants=specs,
        )

    db_session.refresh(song)
    db_session.refresh(asset)
    assert song.status is SongStatus.PROCESSING
    assert song.active_asset_id is None
    assert asset.status is SongAssetStatus.UPLOADED
    assert SongVariantRepository(db_session).list_for_asset(asset.id) == []


def test_celery_on_failure_and_timeout_mark_song_failed_with_safe_reason(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    asset = make_song_asset(db_session, song, status=SongAssetStatus.UPLOADED)

    monkeypatch.setattr("app.worker.tasks.task_session", lambda: task_session(lambda: db_session))
    # Prevent task_session from closing test fixture session prematurely while testing commit path.
    orig_close = db_session.close
    monkeypatch.setattr(db_session, "close", lambda: None)
    try:
        process_upload.on_failure(
            StorageError("secret internal bucket endpoint failure"),
            "task-123",
            (str(asset.id),),
            {},
            None,
        )
        db_session.refresh(song)
        db_session.refresh(asset)
        assert song.status is SongStatus.FAILED
        assert song.status_reason == "Temporary storage error while processing audio. Please retry."
        assert "secret" not in (song.status_reason or "")
        assert asset.status is SongAssetStatus.UPLOADED

        song.status = SongStatus.PROCESSING
        song.status_reason = None
        db_session.flush()
        process_upload.on_failure(
            SoftTimeLimitExceeded(),
            "task-456",
            (),
            {"asset_id": str(asset.id)},
            None,
        )
        db_session.refresh(song)
        assert song.status is SongStatus.FAILED
        assert (
            song.status_reason == "Audio processing exceeded the allowed time limit. Please retry."
        )

        # Direct helper ignores already validated/rejected assets safely.
        assert (
            mark_asset_processing_failed(db_session, asset_id=uuid4(), reason="x")["status"]
            == "not_found"
        )
    finally:
        monkeypatch.setattr(db_session, "close", orig_close)


# ---------------------------------------------------------------- retry endpoint
def test_retry_endpoint_supports_artist_owner_and_admin_enforces_auth_and_state(
    api_env: tuple[TestClient, InMemoryObjectStorage, InMemoryProcessingQueue],
    db_session: Session,
) -> None:
    client, _storage, queue = api_env
    headers_a, _user_a, _artist_a = _register_artist(client, "retry-a@example.test", "Artist A")
    headers_b, _user_b, _artist_b = _register_artist(client, "retry-b@example.test", "Artist B")

    listener_reg = client.post(
        REGISTER,
        json={"email": "retry-l@example.test", "password": PASSWORD, "display_name": "Listener"},
    )
    listener_headers = {"Authorization": f"Bearer {listener_reg.json()['access_token']}"}

    admin_reg = client.post(
        REGISTER,
        json={"email": "retry-adm@example.test", "password": PASSWORD, "display_name": "Admin"},
    )
    admin_user = db_session.get(User, UUID(admin_reg.json()["user"]["id"]))
    assert admin_user is not None
    admin_user.role = UserRole.ADMIN
    db_session.flush()
    admin_headers = {"Authorization": f"Bearer {admin_reg.json()['access_token']}"}

    init_resp = client.post(
        UPLOAD_INIT,
        headers=headers_a,
        json={
            "title": "Retry Track",
            "file_name": "retry.flac",
            "content_type": "audio/flac",
            "size_bytes": 4096,
        },
    )
    song_id = UUID(init_resp.json()["song_id"])
    asset_id = UUID(init_resp.json()["asset_id"])
    song = db_session.get(Song, song_id)
    asset = db_session.get(SongAsset, asset_id)
    assert song is not None and asset is not None

    # Auth & RBAC checks.
    _assert_error(client.post(f"{SONGS}/{song_id}/retry"), 401, "invalid_token")
    _assert_error(
        client.post(f"{SONGS}/{song_id}/retry", headers=listener_headers), 403, "forbidden"
    )
    _assert_error(client.post(f"{SONGS}/{song_id}/retry", headers=headers_b), 403, "forbidden")
    _assert_error(client.post(f"{SONGS}/{uuid4()}/retry", headers=headers_a), 404, "song_not_found")

    # UPLOADING song & PENDING_UPLOAD asset -> 409 invalid_state_transition.
    _assert_error(
        client.post(f"{SONGS}/{song_id}/retry", headers=headers_a),
        409,
        "invalid_state_transition",
    )
    song.status = SongStatus.FAILED
    song.status_reason = "Upload never completed"
    db_session.flush()
    _assert_error(
        client.post(f"{SONGS}/{song_id}/retry", headers=headers_a),
        409,
        "invalid_state_transition",
    )

    # Queue failure rolls back retry state transition cleanly.
    asset.status = SongAssetStatus.REJECTED
    db_session.flush()

    def _q_boom(_asset_id: UUID) -> None:
        raise QueueError("Redis down")

    orig_enqueue = queue.enqueue_process_upload
    queue.enqueue_process_upload = _q_boom  # type: ignore[method-assign]
    _assert_error(
        client.post(f"{SONGS}/{song_id}/retry", headers=headers_a), 503, "queue_unavailable"
    )
    db_session.refresh(song)
    db_session.refresh(asset)
    assert song.status is SongStatus.FAILED
    assert song.status_reason == "Upload never completed"
    assert asset.status is SongAssetStatus.REJECTED

    # Owner artist succeeds.
    queue.enqueue_process_upload = orig_enqueue  # type: ignore[method-assign]
    ok_artist = client.post(f"{SONGS}/{song_id}/retry", headers=headers_a)
    assert ok_artist.status_code == 202
    assert ok_artist.json() == {
        "song_id": str(song_id),
        "asset_id": str(asset_id),
        "status": "PROCESSING",
    }
    db_session.refresh(song)
    db_session.refresh(asset)
    assert song.status is SongStatus.PROCESSING
    assert song.status_reason is None
    assert asset.status is SongAssetStatus.UPLOADED
    assert queue.enqueued_asset_ids == [asset_id]

    # Retrying PROCESSING song is 409.
    _assert_error(
        client.post(f"{SONGS}/{song_id}/retry", headers=headers_a),
        409,
        "invalid_state_transition",
    )

    # Admin can retry another artist's FAILED song too.
    song.status = SongStatus.FAILED
    song.status_reason = "Transcode error"
    db_session.flush()
    ok_admin = client.post(f"{SONGS}/{song_id}/retry", headers=admin_headers)
    assert ok_admin.status_code == 202
    assert ok_admin.json()["status"] == "PROCESSING"
    assert queue.enqueued_asset_ids == [asset_id, asset_id]

    # Soft-deleted song returns 404.
    song.deleted_at = datetime.now(UTC)
    db_session.flush()
    _assert_error(
        client.post(f"{SONGS}/{song_id}/retry", headers=admin_headers), 404, "song_not_found"
    )


# ---------------------------------------------------------------- abandoned upload cleanup
def test_cleanup_abandoned_uploads_removes_old_pending_only_and_is_scheduled(
    db_session: Session,
) -> None:
    assert CLEANUP_ABANDONED_UPLOADS_TASK_NAME in celery_app.tasks
    assert celery_app.conf.task_routes[CLEANUP_ABANDONED_UPLOADS_TASK_NAME] == {
        "queue": QUEUE_DEFAULT
    }
    assert "cleanup-abandoned-uploads" in celery_app.conf.beat_schedule

    storage = InMemoryObjectStorage()
    now = datetime.now(UTC)
    stale_time = now - timedelta(hours=25)
    fresh_time = now - timedelta(hours=2)

    owner = make_user(db_session)
    artist = make_artist(db_session, owner)
    album = make_album(db_session, artist)

    # 1) Stale abandoned draft on album track 1 (with orphaned S3 object).
    stale_song = make_song(
        db_session, owner, album_id=album.id, track_number=1, status=SongStatus.UPLOADING
    )
    credit(db_session, stale_song, artist)
    stale_asset = make_song_asset(
        db_session,
        stale_song,
        status=SongAssetStatus.PENDING_UPLOAD,
        created_at=stale_time,
    )
    storage.put_bytes(bucket=stale_asset.bucket, key=stale_asset.storage_key, data=b"partial")

    # 2) Fresh PENDING_UPLOAD (< 24 h) must survive.
    fresh_song = make_song(db_session, owner, status=SongStatus.UPLOADING)
    fresh_asset = make_song_asset(
        db_session,
        fresh_song,
        status=SongAssetStatus.PENDING_UPLOAD,
        created_at=fresh_time,
    )

    # 3) Completed READY song (> 24 h) + abandoned v2 (> 24 h) -> only v2 cleaned, song preserved!
    ready_song = make_song(db_session, owner, status=SongStatus.READY, duration_ms=10_000)
    ready_v1 = make_song_asset(
        db_session,
        ready_song,
        version=1,
        status=SongAssetStatus.VALIDATED,
        created_at=stale_time,
    )
    storage.put_bytes(bucket=ready_v1.bucket, key=ready_v1.storage_key, data=b"keep-original")
    ready_song.active_asset_id = ready_v1.id
    abandoned_v2 = make_song_asset(
        db_session,
        ready_song,
        version=2,
        status=SongAssetStatus.PENDING_UPLOAD,
        created_at=stale_time,
    )
    storage.put_bytes(bucket=abandoned_v2.bucket, key=abandoned_v2.storage_key, data=b"orphan-v2")
    db_session.flush()

    result = cleanup_abandoned_uploads(db_session, storage, max_age_hours=24, now=now)
    assert result.inspected_assets == 2
    assert result.deleted_assets == 2
    assert result.deleted_songs == 1
    assert result.deleted_objects == 2

    assert db_session.get(SongAsset, stale_asset.id) is None
    assert db_session.get(Song, stale_song.id) is None
    assert storage.head(bucket=stale_asset.bucket, key=stale_asset.storage_key) is None

    # Album track 1 slot freed!
    replacement = make_song(
        db_session, owner, album_id=album.id, track_number=1, status=SongStatus.UPLOADING
    )
    assert replacement.id != stale_song.id

    # Fresh draft and READY v1 untouched.
    assert db_session.get(SongAsset, fresh_asset.id) is not None
    assert db_session.get(Song, ready_song.id) is not None
    assert db_session.get(SongAsset, ready_v1.id) is not None
    assert db_session.get(SongAsset, abandoned_v2.id) is None
    assert storage.get_bytes(bucket=ready_v1.bucket, key=ready_v1.storage_key) == b"keep-original"
    assert storage.head(bucket=abandoned_v2.bucket, key=abandoned_v2.storage_key) is None


def test_cleanup_task_runs_and_handles_missing_objects(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = InMemoryObjectStorage()
    monkeypatch.setattr("app.worker.tasks.task_session", lambda: task_session(lambda: db_session))
    monkeypatch.setattr("app.worker.tasks.S3ObjectStorage.from_settings", lambda _s: storage)
    orig_close = db_session.close
    monkeypatch.setattr(db_session, "close", lambda: None)
    try:
        owner = make_user(db_session)
        song = make_song(db_session, owner, status=SongStatus.UPLOADING)
        make_song_asset(
            db_session,
            song,
            status=SongAssetStatus.PENDING_UPLOAD,
            created_at=datetime.now(UTC) - timedelta(hours=30),
        )
        res = cleanup_abandoned_uploads_task.apply().get()
        assert res == {
            "inspected_assets": 1,
            "deleted_assets": 1,
            "deleted_songs": 1,
            "deleted_objects": 0,
        }
    finally:
        monkeypatch.setattr(db_session, "close", orig_close)


# ---------------------------------------------------------------- Redis + DB integration
@pytest.mark.redis
def test_redis_queue_and_process_upload_task_end_to_end(
    db_client: TestClient, db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    redis_client = _redis_or_skip()
    redis_client.delete(QUEUE_TRANSCODE)
    audio_bytes = _generate_flac_sine(tmp_path / "redis-e2e.flac", duration_s=1.5)
    storage = InMemoryObjectStorage(public_endpoint_url="http://minio.test:9000")

    db_client.app.dependency_overrides[get_object_storage] = lambda: storage
    db_client.app.dependency_overrides[get_processing_queue] = lambda: CeleryProcessingQueue()
    monkeypatch.setattr("app.worker.tasks.S3ObjectStorage.from_settings", lambda _s: storage)
    monkeypatch.setattr("app.worker.tasks.task_session", lambda: task_session(lambda: db_session))
    orig_close = db_session.close
    monkeypatch.setattr(db_session, "close", lambda: None)
    try:
        headers, _uid, _aid = _register_artist(db_client, "redis-t17@example.test", "Redis Artist")
        init_resp = db_client.post(
            UPLOAD_INIT,
            headers=headers,
            json={
                "title": "Redis Pipeline Song",
                "file_name": "redis.flac",
                "content_type": "audio/flac",
                "size_bytes": len(audio_bytes),
            },
        )
        assert init_resp.status_code == 201
        song_id = UUID(init_resp.json()["song_id"])
        asset_id = UUID(init_resp.json()["asset_id"])
        asset = SongAssetRepository(db_session).get_by_id(asset_id)
        assert asset is not None
        storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=audio_bytes)

        comp_resp = db_client.post(
            f"{SONGS}/{song_id}/upload-complete",
            headers=headers,
            json={"asset_id": str(asset_id)},
        )
        assert comp_resp.status_code == 202

        raw_msg = redis_client.lpop(QUEUE_TRANSCODE)
        assert raw_msg is not None
        envelope = json.loads(raw_msg.decode("utf-8"))
        assert envelope["headers"]["task"] == PROCESS_UPLOAD_TASK_NAME
        task_args = json.loads(raw_msg.decode("utf-8"))
        del task_args

        result = process_upload.apply(args=[str(asset_id)]).get()
        assert result["status"] == "ready"
        db_session.refresh(asset)
        song = db_session.get(Song, song_id)
        assert song is not None and song.status is SongStatus.READY
        assert song.active_asset_id == asset.id
        assert len(SongVariantRepository(db_session).list_for_asset(asset_id)) == 3
    finally:
        monkeypatch.setattr(db_session, "close", orig_close)
        redis_client.delete(QUEUE_TRANSCODE)
        db_client.app.dependency_overrides.pop(get_object_storage, None)
        db_client.app.dependency_overrides.pop(get_processing_queue, None)


# ---------------------------------------------------------------- MinIO + DB + Redis integration
@pytest.mark.storage
@pytest.mark.redis
def test_minio_db_redis_full_pipeline_upload_to_ready(
    db_client: TestClient, db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    redis_client = _redis_or_skip()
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
    redis_client.delete(QUEUE_TRANSCODE)
    audio_bytes = _generate_flac_sine(tmp_path / "minio-e2e.flac", duration_s=1.5)

    db_client.app.dependency_overrides[get_object_storage] = lambda: s3_storage
    db_client.app.dependency_overrides[get_processing_queue] = lambda: CeleryProcessingQueue()
    monkeypatch.setattr("app.worker.tasks.task_session", lambda: task_session(lambda: db_session))
    orig_close = db_session.close
    monkeypatch.setattr(db_session, "close", lambda: None)
    try:
        headers, _uid, _aid = _register_artist(db_client, "minio-t17@example.test", "MinIO Artist")
        init_resp = db_client.post(
            UPLOAD_INIT,
            headers=headers,
            json={
                "title": "MinIO Song",
                "file_name": "minio.flac",
                "content_type": "audio/flac",
                "size_bytes": len(audio_bytes),
            },
        )
        assert init_resp.status_code == 201
        song_id = UUID(init_resp.json()["song_id"])
        asset_id = UUID(init_resp.json()["asset_id"])
        upload_spec = init_resp.json()["upload"]

        put_resp = httpx.put(
            upload_spec["url"], content=audio_bytes, headers=upload_spec["headers"], timeout=10.0
        )
        assert put_resp.status_code in {200, 204}

        comp_resp = db_client.post(
            f"{SONGS}/{song_id}/upload-complete",
            headers=headers,
            json={"asset_id": str(asset_id)},
        )
        assert comp_resp.status_code == 202
        assert redis_client.lpop(QUEUE_TRANSCODE) is not None

        outcome = process_upload.apply(args=[str(asset_id)]).get()
        assert outcome["status"] == "ready"
        asset = SongAssetRepository(db_session).get_by_id(asset_id)
        song = db_session.get(Song, song_id)
        assert asset is not None and song is not None
        assert song.status is SongStatus.READY
        assert song.active_asset_id == asset.id
        assert asset.master_manifest_key is not None
        assert (
            s3_storage.head(bucket=settings.s3_bucket_media, key=asset.master_manifest_key)
            is not None
        )
        assert s3_storage.head(bucket=asset.bucket, key=asset.storage_key) is not None
    finally:
        monkeypatch.setattr(db_session, "close", orig_close)
        redis_client.delete(QUEUE_TRANSCODE)
        db_client.app.dependency_overrides.pop(get_object_storage, None)
        db_client.app.dependency_overrides.pop(get_processing_queue, None)
