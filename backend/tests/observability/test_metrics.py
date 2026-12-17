"""Unit, API, DB, and Redis tests for Prometheus metrics and `/metrics` protection (T39)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
import redis
from fastapi import APIRouter
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_object_storage, get_processing_queue
from app.core.config import Settings, get_settings
from app.main import create_app
from app.modules.observability.metrics import METRICS_REGISTRY
from app.modules.observability.service import (
    normalize_http_method,
    observe_processing_stage,
    record_playback_events,
    record_processing_job,
    record_stream_authorization,
    record_upload,
    set_celery_queue_depth,
    status_class_for_code,
    time_processing_stage,
)
from app.modules.uploads.models import SongAsset
from app.modules.uploads.probe import AudioProbeResult
from app.modules.uploads.processing import process_uploaded_asset
from app.modules.uploads.queue import InMemoryProcessingQueue
from app.modules.uploads.transcode import TranscodedRendition
from app.platform.storage import InMemoryObjectStorage
from app.worker.queues import QUEUE_TRANSCODE
from app.worker.tasks import ping

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
UPLOAD_INIT = "/api/v1/songs/upload-init"
SONGS = "/api/v1/songs"
PLAYBACK_EVENTS = "/api/v1/playback/events"
PASSWORD = "copper-lantern-88"


def _sample(metric_name: str, labels: dict[str, str] | None = None) -> float:
    val = METRICS_REGISTRY.get_sample_value(metric_name, labels or {})
    return float(val) if val is not None else 0.0


# ---------------------------------------------------------------- unit tests
def test_bounded_label_helpers_and_validation() -> None:
    assert normalize_http_method("get") == "GET"
    assert normalize_http_method("PURGE") == "OTHER"
    assert status_class_for_code(201) == "2xx"
    assert status_class_for_code(404) == "4xx"
    assert status_class_for_code(999) == "5xx"

    with pytest.raises(ValueError):
        record_upload("arbitrary")
    with pytest.raises(ValueError):
        record_processing_job("unknown")
    with pytest.raises(ValueError):
        observe_processing_stage("custom", 1.0)
    with pytest.raises(ValueError):
        set_celery_queue_depth("unbounded-queue", 1)
    with pytest.raises(ValueError):
        record_stream_authorization("bad")


def test_domain_metric_counters_histograms_and_task_retry_increment() -> None:
    before_init = _sample("uploads_total", {"outcome": "init"})
    before_accepted = _sample("playback_events_ingested_total", {"outcome": "accepted"})
    before_dup = _sample("playback_events_ingested_total", {"outcome": "duplicate"})
    before_rej = _sample("playback_events_ingested_total", {"outcome": "rejected"})
    before_probe_count = _sample("processing_duration_seconds_count", {"stage": "probe"})
    before_retried = _sample("processing_jobs_total", {"outcome": "retried"})

    record_upload("init")
    record_playback_events(accepted=3, duplicates=2, rejected=1)
    with time_processing_stage("probe"):
        pass
    ping.on_retry(RuntimeError("transient"), "tid-1", (), {}, None)

    assert _sample("uploads_total", {"outcome": "init"}) == before_init + 1.0
    assert (
        _sample("playback_events_ingested_total", {"outcome": "accepted"}) == before_accepted + 3.0
    )
    assert _sample("playback_events_ingested_total", {"outcome": "duplicate"}) == before_dup + 2.0
    assert _sample("playback_events_ingested_total", {"outcome": "rejected"}) == before_rej + 1.0
    assert (
        _sample("processing_duration_seconds_count", {"stage": "probe"}) == before_probe_count + 1.0
    )
    assert _sample("processing_jobs_total", {"outcome": "retried"}) == before_retried + 1.0


# ---------------------------------------------------------------- route templates & /metrics auth
def test_http_metrics_use_route_templates_and_never_raw_ids() -> None:
    app = create_app(Settings(app_env="test"))
    test_router = APIRouter(prefix="/_test")

    @test_router.get("/items/{item_id}")
    def get_item(item_id: UUID) -> dict[str, str]:
        return {"item_id": str(item_id)}

    app.include_router(test_router)

    raw_uuid = str(uuid4())
    unmatched_path = f"/api/v1/not-a-route-{uuid4()}"

    before_health = _sample(
        "http_requests_total",
        {"method": "GET", "route": "/health", "status_class": "2xx"},
    )
    before_item_template = _sample(
        "http_requests_total",
        {"method": "GET", "route": "/_test/items/{item_id}", "status_class": "2xx"},
    )
    before_unmatched = _sample(
        "http_requests_total",
        {"method": "GET", "route": "unmatched", "status_class": "4xx"},
    )

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get(f"/_test/items/{raw_uuid}").status_code == 200
        assert client.get(unmatched_path).status_code == 404

        assert (
            _sample(
                "http_requests_total",
                {"method": "GET", "route": "/health", "status_class": "2xx"},
            )
            == before_health + 1.0
        )
        assert (
            _sample(
                "http_requests_total",
                {"method": "GET", "route": "/_test/items/{item_id}", "status_class": "2xx"},
            )
            == before_item_template + 1.0
        )
        assert (
            _sample(
                "http_requests_total",
                {"method": "GET", "route": "unmatched", "status_class": "4xx"},
            )
            == before_unmatched + 1.0
        )

        metrics_resp = client.get("/metrics")
        assert metrics_resp.status_code == 200
        assert "text/plain" in metrics_resp.headers["content-type"]
        body = metrics_resp.text
        assert raw_uuid not in body
        assert unmatched_path not in body
        for family in (
            "http_requests_total",
            "http_request_duration_seconds",
            "uploads_total",
            "processing_jobs_total",
            "processing_duration_seconds",
            "celery_queue_depth",
            "playback_events_ingested_total",
            "stream_authorizations_total",
        ):
            assert family in body


@pytest.mark.anyio
async def test_metrics_endpoint_protection_by_setting_bearer_and_network() -> None:
    disabled_app = create_app(Settings(app_env="test", metrics_enabled=False))
    with TestClient(disabled_app) as disabled_client:
        assert disabled_client.get("/metrics").status_code == 404

    token_app = create_app(Settings(app_env="test", metrics_bearer_token="metrics-secret-tok"))
    with TestClient(token_app) as token_client:
        assert token_client.get("/metrics").status_code == 401
        assert (
            token_client.get(
                "/metrics", headers={"Authorization": "Bearer wrong-token"}
            ).status_code
            == 403
        )
        ok = token_client.get("/metrics", headers={"Authorization": "Bearer metrics-secret-tok"})
        assert ok.status_code == 200
        assert "http_requests_total" in ok.text

    prod_app = create_app(
        Settings(
            app_env="production",
            jwt_secret_key="prod-jwt-secret-key-at-least-32-bytes",
            stream_signing_secret="prod-stream-secret-key-at-least-32b",
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=prod_app, client=("8.8.8.8", 54321)),
        base_url="http://testserver",
    ) as public_client:
        assert (await public_client.get("/metrics")).status_code == 403

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=prod_app, client=("10.1.2.3", 54321)),
        base_url="http://testserver",
    ) as internal_client:
        assert (await internal_client.get("/metrics")).status_code == 200


# ---------------------------------------------------------------- DB + Redis integration
@pytest.mark.db
def test_end_to_end_pipeline_streaming_and_events_update_prometheus_metrics(
    db_client: TestClient,
    db_session: Session,
) -> None:
    storage = InMemoryObjectStorage(public_endpoint_url="http://minio.test:9000")
    queue = InMemoryProcessingQueue()
    db_client.app.dependency_overrides[get_object_storage] = lambda: storage
    db_client.app.dependency_overrides[get_processing_queue] = lambda: queue

    before_init = _sample("uploads_total", {"outcome": "init"})
    before_complete = _sample("uploads_total", {"outcome": "complete"})
    before_ready = _sample("processing_jobs_total", {"outcome": "ready"})
    before_stream_ok = _sample("stream_authorizations_total", {"outcome": "authorized"})
    before_stream_404 = _sample("stream_authorizations_total", {"outcome": "not_found"})
    before_ev_ok = _sample("playback_events_ingested_total", {"outcome": "accepted"})

    try:
        reg = db_client.post(
            REGISTER,
            json={"email": "metrics@example.test", "password": PASSWORD, "display_name": "M"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        assert (
            db_client.post(ARTISTS_ME, headers=headers, json={"name": "Metrics Artist"}).status_code
            == 201
        )

        payload = b"ID3-metrics-test"
        init_resp = db_client.post(
            UPLOAD_INIT,
            headers=headers,
            json={
                "title": "Metrics Song",
                "file_name": "metrics.mp3",
                "content_type": "audio/mpeg",
                "size_bytes": len(payload),
            },
        )
        assert init_resp.status_code == 201
        song_id = init_resp.json()["song_id"]
        asset_id = init_resp.json()["asset_id"]
        asset = db_session.get(SongAsset, UUID(asset_id))
        assert asset is not None
        storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=payload)

        complete_resp = db_client.post(
            f"{SONGS}/{song_id}/upload-complete",
            headers=headers,
            json={"asset_id": asset_id},
        )
        assert complete_resp.status_code == 202

        def _fake_probe(_path: Path) -> AudioProbeResult:
            return AudioProbeResult(
                codec_name="mp3",
                format_name="mp3",
                duration_ms=180_000,
                bit_rate=320_000,
                sample_rate=44_100,
                channels=2,
                raw_probe={"format": {"duration": "180.0"}},
            )

        def _fake_transcode(
            _src: Path, out_root: Path, _probe: AudioProbeResult
        ) -> list[TranscodedRendition]:
            variant_dir = out_root / "128k"
            variant_dir.mkdir(parents=True, exist_ok=True)
            init_path = variant_dir / "init.mp4"
            seg_path = variant_dir / "seg_00001.m4s"
            playlist_path = variant_dir / "index.m3u8"
            init_path.write_bytes(b"init")
            seg_path.write_bytes(b"seg1")
            playlist_path.write_text("#EXTM3U\n#EXTINF:6.0,\nseg_00001.m4s\n", encoding="utf-8")
            return [
                TranscodedRendition(
                    bitrate_kbps=128,
                    codec="aac",
                    container="hls_fmp4",
                    output_dir=variant_dir,
                    playlist_path=playlist_path,
                    init_path=init_path,
                    segment_paths=(seg_path,),
                    segment_count=1,
                    duration_ms=6000,
                    size_bytes=8,
                )
            ]

        proc_result = process_uploaded_asset(
            db_session,
            storage,
            asset.id,
            prober=_fake_probe,
            transcoder=_fake_transcode,
        )
        assert proc_result["status"] == "ready"

        assert db_client.get(f"{SONGS}/{uuid4()}/stream", headers=headers).status_code == 404
        assert db_client.get(f"{SONGS}/{song_id}/stream", headers=headers).status_code == 200

        ev_resp = db_client.post(
            PLAYBACK_EVENTS,
            headers=headers,
            json={
                "events": [
                    {
                        "client_event_id": str(uuid4()),
                        "song_id": song_id,
                        "version": 1,
                        "event_type": "start",
                        "position_ms": 0,
                        "played_ms": 0,
                        "bitrate_kbps": 128,
                        "session_id": str(uuid4()),
                        "occurred_at": datetime.now(UTC).isoformat(),
                    }
                ]
            },
        )
        assert ev_resp.status_code == 202

        assert _sample("uploads_total", {"outcome": "init"}) == before_init + 1.0
        assert _sample("uploads_total", {"outcome": "complete"}) == before_complete + 1.0
        assert _sample("processing_jobs_total", {"outcome": "ready"}) == before_ready + 1.0
        assert _sample("stream_authorizations_total", {"outcome": "authorized"}) == (
            before_stream_ok + 1.0
        )
        assert _sample("stream_authorizations_total", {"outcome": "not_found"}) == (
            before_stream_404 + 1.0
        )
        assert _sample("playback_events_ingested_total", {"outcome": "accepted"}) == (
            before_ev_ok + 1.0
        )
    finally:
        db_client.app.dependency_overrides.pop(get_object_storage, None)
        db_client.app.dependency_overrides.pop(get_processing_queue, None)


@pytest.mark.redis
def test_metrics_endpoint_reports_redis_celery_queue_depth(client: TestClient) -> None:
    settings = get_settings()
    r = redis.Redis.from_url(settings.celery_broker_url, socket_connect_timeout=1.0)
    try:
        r.ping()
    except redis.RedisError as exc:
        reason = f"Redis not reachable at {settings.celery_broker_url}: {exc}"
        if os.environ.get("REQUIRE_REDIS") == "1":
            pytest.fail(f"REQUIRE_REDIS=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run Redis tests")

    r.delete(QUEUE_TRANSCODE)
    try:
        r.rpush(QUEUE_TRANSCODE, b'{"id": "1"}', b'{"id": "2"}')
        resp = client.get("/metrics")
        assert resp.status_code == 200
        assert 'celery_queue_depth{queue="transcode"} 2.0' in resp.text
    finally:
        r.delete(QUEUE_TRANSCODE)
