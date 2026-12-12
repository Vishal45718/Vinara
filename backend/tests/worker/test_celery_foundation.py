"""Unit and Redis/DB integration tests for Celery worker foundation (T14)."""

from __future__ import annotations

import json
import logging
import os
from typing import Any
from uuid import UUID, uuid4

import pytest
import redis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError as KombuOperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import ProcessingQueueDep, get_object_storage, get_processing_queue
from app.core.config import Settings, get_settings
from app.core.errors import QueueError, StorageError
from app.modules.uploads.models import SongAsset
from app.modules.uploads.queue import CeleryProcessingQueue, InMemoryProcessingQueue
from app.platform.storage import InMemoryObjectStorage
from app.worker.celery_app import (
    DEFAULT_SOFT_TIME_LIMIT_SECONDS,
    DEFAULT_TIME_LIMIT_SECONDS,
    SonaraTask,
    celery_app,
    get_task_log_context,
    task_session,
)
from app.worker.queues import PROCESS_UPLOAD_TASK_NAME, QUEUE_DEFAULT, QUEUE_TRANSCODE
from app.worker.tasks import ping, process_upload

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
UPLOAD_INIT = "/api/v1/songs/upload-init"
SONGS = "/api/v1/songs"
PASSWORD = "tangerine-orbit-47"


def _redis_client_or_skip() -> redis.Redis[bytes]:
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


# ---------------------------------------------------------------- unit tests
def test_celery_app_queues_routing_and_reliability_settings() -> None:
    queue_names = {queue.name for queue in celery_app.conf.task_queues}
    assert queue_names == {QUEUE_DEFAULT, QUEUE_TRANSCODE}
    assert celery_app.conf.task_default_queue == QUEUE_DEFAULT
    assert celery_app.conf.task_routes[PROCESS_UPLOAD_TASK_NAME] == {"queue": QUEUE_TRANSCODE}
    assert celery_app.conf.task_routes["system.ping"] == {"queue": QUEUE_DEFAULT}
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"
    assert celery_app.conf.accept_content == ["json"]
    assert celery_app.conf.task_soft_time_limit == DEFAULT_SOFT_TIME_LIMIT_SECONDS
    assert celery_app.conf.task_time_limit == DEFAULT_TIME_LIMIT_SECONDS


def test_tasks_are_registered_with_expected_retry_and_base_class() -> None:
    assert "system.ping" in celery_app.tasks
    assert PROCESS_UPLOAD_TASK_NAME in celery_app.tasks

    task = celery_app.tasks[PROCESS_UPLOAD_TASK_NAME]
    assert isinstance(task, SonaraTask)
    assert task.queue == QUEUE_TRANSCODE
    assert task.retry_backoff is True
    assert task.max_retries == 3
    assert set(task.autoretry_for) >= {ConnectionError, TimeoutError, StorageError}


def test_sonara_task_binds_and_clears_logging_context_and_runs_stub(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class _FakeSession:
        def rollback(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        "app.worker.tasks.task_session", lambda: task_session(lambda: _FakeSession())
    )  # type: ignore[arg-type,return-value]
    monkeypatch.setattr(
        "app.worker.tasks.process_uploaded_asset",
        lambda _session, _storage, parsed_id: {"asset_id": str(parsed_id), "status": "stub_ok"},
    )
    asset_id = str(uuid4())

    assert get_task_log_context() is None
    with caplog.at_level(logging.INFO, logger="app.worker.celery_app"):
        result = process_upload.apply(args=[asset_id]).get()
    assert result == {"asset_id": asset_id, "status": "stub_ok"}
    assert get_task_log_context() is None
    assert "task.start name=uploads.process_upload" in caplog.text
    assert "task.finish name=uploads.process_upload" in caplog.text
    assert ping.apply().get() == "pong"


def test_process_upload_rejects_invalid_uuid() -> None:
    with pytest.raises(ValueError):
        process_upload("not-a-uuid")


def test_task_session_rolls_back_on_error_and_always_closes() -> None:
    events: list[str] = []

    class _FakeSession:
        def rollback(self) -> None:
            events.append("rollback")

        def close(self) -> None:
            events.append("close")

    def _factory() -> _FakeSession:
        return _FakeSession()

    factory: sessionmaker[Session] = _factory  # type: ignore[assignment]
    with task_session(factory):
        events.append("ok")
    assert events == ["ok", "close"]

    events.clear()
    with pytest.raises(RuntimeError), task_session(factory):
        raise RuntimeError("boom")
    assert events == ["rollback", "close"]


def test_celery_processing_queue_sends_to_transcode_and_maps_broker_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict[str, Any]] = []

    def _fake_send_task(name: str, *, args: list[str], queue: str) -> None:
        sent.append({"name": name, "args": args, "queue": queue})

    monkeypatch.setattr(celery_app, "send_task", _fake_send_task)
    asset_id = uuid4()
    CeleryProcessingQueue().enqueue_process_upload(asset_id)
    assert sent == [
        {"name": PROCESS_UPLOAD_TASK_NAME, "args": [str(asset_id)], "queue": QUEUE_TRANSCODE}
    ]

    def _broken_send_task(*_args: Any, **_kwargs: Any) -> None:
        raise KombuOperationalError("Redis down")

    monkeypatch.setattr(celery_app, "send_task", _broken_send_task)
    with pytest.raises(QueueError) as err:
        CeleryProcessingQueue().enqueue_process_upload(asset_id)
    assert err.value.status_code == 503
    assert err.value.code == "queue_unavailable"


def test_get_processing_queue_defaults_to_celery_and_supports_override() -> None:
    app = FastAPI()
    app.state.settings = Settings(app_env="test")

    @app.get("/queue")
    def _q(queue: ProcessingQueueDep) -> dict[str, str]:
        return {"type": type(queue).__name__}

    client = TestClient(app)
    assert client.get("/queue").json() == {"type": "CeleryProcessingQueue"}
    assert isinstance(app.state.processing_queue, CeleryProcessingQueue)

    fake = InMemoryProcessingQueue()
    app.dependency_overrides[get_processing_queue] = lambda: fake
    assert client.get("/queue").json() == {"type": "InMemoryProcessingQueue"}


# ---------------------------------------------------------------- Redis + DB integration
@pytest.mark.redis
def test_upload_complete_enqueues_on_redis_transcode_queue_and_task_executes(
    db_client: TestClient, db_session: Session
) -> None:
    redis_client = _redis_client_or_skip()
    redis_client.delete(QUEUE_TRANSCODE)

    storage = InMemoryObjectStorage(public_endpoint_url="http://minio.test:9000")
    db_client.app.dependency_overrides[get_object_storage] = lambda: storage
    db_client.app.dependency_overrides[get_processing_queue] = lambda: CeleryProcessingQueue()
    try:
        reg = db_client.post(
            REGISTER,
            json={"email": "worker-e2e@example.test", "password": PASSWORD, "display_name": "W"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        assert (
            db_client.post(ARTISTS_ME, headers=headers, json={"name": "Worker Artist"}).status_code
            == 201
        )

        payload = b"ID3-redis-queue-test"
        init_resp = db_client.post(
            UPLOAD_INIT,
            headers=headers,
            json={
                "title": "Queued Song",
                "file_name": "queued.mp3",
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
        assert complete_resp.json() == {"song_id": song_id, "status": "PROCESSING"}

        raw_msg = redis_client.lpop(QUEUE_TRANSCODE)
        assert raw_msg is not None
        envelope = json.loads(raw_msg.decode("utf-8"))
        assert envelope["headers"]["task"] == PROCESS_UPLOAD_TASK_NAME
    finally:
        redis_client.delete(QUEUE_TRANSCODE)
        db_client.app.dependency_overrides.pop(get_object_storage, None)
        db_client.app.dependency_overrides.pop(get_processing_queue, None)
