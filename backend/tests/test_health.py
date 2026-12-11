from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api import health


def test_health_is_ok_without_dependencies(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ready_ok_when_all_checks_pass(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        health, "READINESS_CHECKS", {"database": lambda: None, "redis": lambda: None}
    )
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


def test_ready_returns_503_when_a_dependency_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom() -> None:
        raise ConnectionError("down")

    monkeypatch.setattr(health, "READINESS_CHECKS", {"database": lambda: None, "redis": boom})
    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"] == {"database": "ok", "redis": "fail"}
