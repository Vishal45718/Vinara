from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from starlette.requests import Request

from app.api import health
from app.platform.storage.memory import InMemoryObjectStorage


def test_health_is_ok_without_dependencies(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ready_ok_when_all_checks_pass(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        health,
        "READINESS_CHECKS",
        {name: lambda _request: None for name in ("database", "redis", "storage", "worker")},
    )
    response = client.get("/ready", headers={"X-Request-ID": "readiness-down-1"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {"database": "ok", "redis": "ok", "storage": "ok", "worker": "ok"},
    }
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("dependency", ["database", "redis", "storage", "worker"])
def test_ready_returns_503_when_each_dependency_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    dependency: str,
) -> None:
    def boom(_request: Request) -> None:
        raise ConnectionError("secret endpoint and credentials")

    checks = {name: lambda _request: None for name in ("database", "redis", "storage", "worker")}
    checks[dependency] = boom
    monkeypatch.setattr(health, "READINESS_CHECKS", checks)
    response = client.get("/ready", headers={"X-Request-ID": "readiness-down-1"})
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"] == {
        name: "fail" if name == dependency else "ok"
        for name in ("database", "redis", "storage", "worker")
    }
    assert "secret" not in response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"] == "readiness-down-1"


@pytest.mark.parametrize("failure", [ConnectionError, TimeoutError])
def test_ready_reports_dependency_outages_and_timeouts_without_details(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    failure: type[Exception],
) -> None:
    def broken(_request: Request) -> None:
        raise failure("internal endpoint must not be returned")

    monkeypatch.setattr(health, "READINESS_CHECKS", {"storage": broken})
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "checks": {"storage": "fail"}}
    assert "internal endpoint" not in response.text


def test_health_remains_live_without_auth_or_dependency_access(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(_request: Request) -> None:
        raise TimeoutError("dependency unavailable")

    monkeypatch.setattr(health, "READINESS_CHECKS", {"database": unavailable})
    response = client.get(
        "/health",
        headers={"Authorization": "Bearer not-a-health-token", "X-Request-ID": "bad\nvalue"},
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"] != "bad\nvalue"


def test_ready_uses_database_and_redis_with_storage_and_worker_probes(
    client: TestClient,
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.app.state.settings.database_url = db_engine.url.render_as_string(hide_password=False)
    client.app.state.object_storage = InMemoryObjectStorage()
    monkeypatch.setattr(
        health.celery_app.control,
        "ping",
        lambda **_kwargs: [{"worker@local": {"ok": "pong"}}],
    )

    response = client.get(
        "/ready",
        headers={
            "X-Request-ID": "readiness-check-1",
            "Authorization": "Bearer invalid-health-token",
        },
    )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "readiness-check-1"
    assert response.json() == {
        "status": "ok",
        "checks": {"database": "ok", "redis": "ok", "storage": "ok", "worker": "ok"},
    }


def test_worker_probe_times_out_when_no_worker_replies(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timeouts: list[float] = []

    def no_worker(*, timeout: float, **_kwargs: object) -> list[dict[str, str]]:
        timeouts.append(timeout)
        return []

    monkeypatch.setattr(health.celery_app.control, "ping", no_worker)
    with pytest.raises(TimeoutError):
        health.check_worker(Request({"type": "http", "app": client.app}))
    assert len(timeouts) == 1
    assert 0 < timeouts[0] <= client.app.state.settings.healthcheck_timeout_seconds


def test_storage_probe_checks_both_private_buckets(client: TestClient) -> None:
    class BucketProbe(InMemoryObjectStorage):
        def __init__(self) -> None:
            super().__init__()
            self.checked: list[str] = []

        def check_bucket(self, *, bucket: str) -> None:
            self.checked.append(bucket)

    storage = BucketProbe()
    client.app.state.object_storage = storage
    health.check_storage(Request({"type": "http", "app": client.app}))
    assert storage.checked == ["sonara-originals", "sonara-media"]
