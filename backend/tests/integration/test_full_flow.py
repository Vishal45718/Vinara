"""End-to-end backend flow test: register -> upload -> READY -> search -> stream -> rollup."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_object_storage, get_processing_queue
from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.analytics.partitions import ensure_playback_events_partition
from app.modules.analytics.rollups import run_daily_rollup
from app.modules.streaming.signer import HmacEdgeStreamSigner
from app.modules.uploads.processing import process_uploaded_asset
from app.modules.uploads.queue import InMemoryProcessingQueue
from app.platform.storage.memory import InMemoryObjectStorage

_FFMPEG = shutil.which("ffmpeg")
_FFPROBE = shutil.which("ffprobe")


def _generate_wav_bytes(tmp_path: Path) -> bytes:
    assert _FFMPEG is not None
    wav_path = tmp_path / "integration-tone.wav"
    subprocess.run(  # noqa: S603
        [
            _FFMPEG,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(wav_path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return wav_path.read_bytes()


@pytest.mark.db
def test_full_end_to_end_artist_upload_stream_analytics_flow(
    db_session: Session,
    tmp_path: Path,
) -> None:
    if _FFMPEG is None or _FFPROBE is None:
        pytest.skip("ffmpeg/ffprobe not installed; required for full upload-to-READY flow")

    storage = InMemoryObjectStorage()
    queue = InMemoryProcessingQueue()
    settings = Settings(app_env="test")
    app = create_app(settings)

    def override_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_object_storage] = lambda: storage
    app.dependency_overrides[get_processing_queue] = lambda: queue

    audio_bytes = _generate_wav_bytes(tmp_path)
    sha256_hex = hashlib.sha256(audio_bytes).hexdigest()

    with TestClient(app) as client:
        # 1. Register user
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "e2e-artist@example.com",
                "password": "e2e-strong-password-99",
                "display_name": "E2E Artist",
            },
        )
        assert reg.status_code == 201, reg.text
        tokens = reg.json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}

        # 2. Create artist profile (promotes role to artist)
        artist_res = client.post(
            "/api/v1/artists/me",
            headers=headers,
            json={"name": "E2E Synthwave", "bio": "Integration test artist"},
        )
        assert artist_res.status_code == 201, artist_res.text

        # Refresh token so claims reflect artist role
        refreshed = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": tokens["refresh_token"]},
        )
        assert refreshed.status_code == 200, refreshed.text
        headers = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}

        # 3. Create album
        album_res = client.post(
            "/api/v1/albums",
            headers=headers,
            json={"title": "E2E Horizons", "album_type": "album"},
        )
        assert album_res.status_code == 201, album_res.text
        album_id = album_res.json()["id"]

        # 4. Upload init
        init_res = client.post(
            "/api/v1/songs/upload-init",
            headers=headers,
            json={
                "title": "Midnight Integration",
                "album_id": album_id,
                "track_number": 1,
                "disc_number": 1,
                "file_name": "midnight.wav",
                "content_type": "audio/wav",
                "size_bytes": len(audio_bytes),
            },
        )
        assert init_res.status_code == 201, init_res.text
        init_body = init_res.json()
        song_id = UUID(init_body["song_id"])
        asset_id = UUID(init_body["asset_id"])
        storage_key = urlparse(init_body["upload"]["url"]).path.removeprefix(
            f"/{settings.s3_bucket_originals}/"
        )

        # 5. Simulate direct-to-storage upload
        storage.put_bytes(
            bucket=settings.s3_bucket_originals,
            key=storage_key,
            data=audio_bytes,
            content_type="audio/wav",
        )

        # 6. Upload complete -> PROCESSING & enqueued
        complete_res = client.post(
            f"/api/v1/songs/{song_id}/upload-complete",
            headers=headers,
            json={"asset_id": str(asset_id), "sha256": sha256_hex},
        )
        assert complete_res.status_code == 202, complete_res.text
        assert queue.enqueued_asset_ids == [asset_id]

        # 7. Run worker processing pipeline (ffprobe + ffmpeg HLS + manifest + publish)
        process_uploaded_asset(
            db_session,
            storage=storage,
            settings=settings,
            asset_id=asset_id,
        )

        song_detail = client.get(f"/api/v1/songs/{song_id}")
        assert song_detail.status_code == 200, song_detail.text
        assert song_detail.json()["title"] == "Midnight Integration"

        # 8. Search finds the READY song
        search_res = client.get(
            "/api/v1/search", params={"q": "Midnight Integration", "type": "songs"}
        )
        assert search_res.status_code == 200, search_res.text
        assert any(item["id"] == str(song_id) for item in search_res.json()["songs"])

        # 9. Stream authorization returns valid HMAC-signed manifest URL
        stream_res = client.get(f"/api/v1/songs/{song_id}/stream", headers=headers)
        assert stream_res.status_code == 200, stream_res.text
        manifest_url = stream_res.json()["manifest_url"]
        raw_path = "/" + manifest_url.split("://", 1)[1].split("/", 1)[1]
        verified = HmacEdgeStreamSigner.from_settings(settings).verify_path(raw_path)
        assert verified.song_id == str(song_id)

        # 10. Playback event ingestion (>= 30s valid play)
        today = datetime.now(UTC).date()
        ensure_playback_events_partition(db_session, today.year, today.month)
        occurred_at = datetime.now(UTC).isoformat()
        events_res = client.post(
            "/api/v1/playback/events",
            headers=headers,
            json={
                "events": [
                    {
                        "client_event_id": str(uuid4()),
                        "song_id": str(song_id),
                        "version": 1,
                        "event_type": "complete",
                        "position_ms": 35_000,
                        "played_ms": 35_000,
                        "bitrate_kbps": 128,
                        "session_id": str(uuid4()),
                        "occurred_at": occurred_at,
                    }
                ]
            },
        )
        assert events_res.status_code == 202, events_res.text
        assert events_res.json()["accepted"] == 1

        # 11. Daily rollup aggregates play & updates songs.play_count
        run_daily_rollup(db_session, target_day=today)

        # 12. Artist analytics reflects the valid play
        analytics_res = client.get(
            "/api/v1/artists/me/analytics",
            headers=headers,
            params={"from": today.isoformat(), "to": today.isoformat()},
        )
        assert analytics_res.status_code == 200, analytics_res.text
        analytics_body = analytics_res.json()
        assert analytics_body["total_valid_plays"] == 1
        assert any(s["song_id"] == str(song_id) for s in analytics_body["top_songs"])

        # 13. Trending returns the song
        trending_res = client.get("/api/v1/trending", params={"window": "7d"})
        assert trending_res.status_code == 200, trending_res.text
        assert any(item["song_id"] == str(song_id) for item in trending_res.json()["songs"])
