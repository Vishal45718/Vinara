"""Error reporting configuration, scrubbing, and API/worker capture tests (T40)."""

from __future__ import annotations

from typing import Any

import pytest
import redis
from fastapi import APIRouter, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors_tracking import capture_error, initialize_error_tracking, scrub_event
from app.main import create_app
from app.worker.celery_app import SonaraTask


def test_tracking_is_disabled_without_dsn_or_when_explicitly_disabled(monkeypatch: Any) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "app.core.errors_tracking.sentry_sdk.init", lambda **kwargs: calls.append(kwargs)
    )

    assert not initialize_error_tracking(Settings(app_env="test"))
    assert not initialize_error_tracking(
        Settings(
            app_env="test",
            sentry_dsn="https://public@example.invalid/1",
            error_tracking_enabled=False,
        )
    )
    assert calls == []


def test_tracking_initializes_with_release_environment_and_scrubbing(monkeypatch: Any) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "app.core.errors_tracking.sentry_sdk.init", lambda **kwargs: calls.append(kwargs)
    )
    settings = Settings(
        app_env="staging",
        app_version="0.2.0",
        sentry_dsn="https://public@example.invalid/1",
    )

    assert initialize_error_tracking(settings)
    assert calls[0]["environment"] == "staging"
    assert calls[0]["release"] == "0.2.0"
    assert calls[0]["max_request_body_size"] == "never"
    assert calls[0]["data_collection"] == {"user_info": False, "http_bodies": []}
    assert calls[0]["before_send"] is scrub_event


def test_capture_is_noop_without_configuration(monkeypatch: Any) -> None:
    calls: list[BaseException] = []
    monkeypatch.setattr("app.core.errors_tracking.sentry_sdk.capture_exception", calls.append)
    capture_error(RuntimeError("failure"), settings=Settings(app_env="test"))
    capture_error(
        RuntimeError("failure"),
        settings=Settings(
            app_env="test",
            error_tracking_enabled=False,
            sentry_dsn="https://public@example.invalid/1",
        ),
    )
    assert calls == []


def test_capture_reports_opaque_correlations_and_safe_tags(monkeypatch: Any) -> None:
    class ScopeSpy:
        tags: dict[str, str]
        user: dict[str, str] | None

        def __init__(self) -> None:
            self.tags = {}
            self.user = None

        def set_tag(self, key: str, value: str) -> None:
            self.tags[key] = value

        def set_user(self, value: dict[str, str]) -> None:
            self.user = value

    scope = ScopeSpy()
    reports: list[BaseException] = []

    class ScopeContext:
        def __enter__(self) -> ScopeSpy:
            return scope

        def __exit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr("app.core.errors_tracking.sentry_sdk.new_scope", ScopeContext)
    monkeypatch.setattr("app.core.errors_tracking.sentry_sdk.capture_exception", reports.append)
    error = RuntimeError("worker failed")
    settings = Settings(
        app_env="staging",
        app_version="0.2.0",
        sentry_dsn="https://public@example.invalid/1",
    )

    capture_error(
        error,
        settings=settings,
        request_id="req-report-1",
        user_id="opaque-user-7",
        tags={"component": "api", "password": "must-drop"},
    )

    assert reports == [error]
    assert scope.tags == {
        "environment": "staging",
        "release": "0.2.0",
        "request_id": "req-report-1",
        "component": "api",
    }
    assert scope.user == {"id": "opaque-user-7"}


def test_scrubber_removes_body_credentials_query_strings_and_pii() -> None:
    event: dict[str, Any] = {
        "request": {
            "url": "https://api.example.test/path?access_token=private#fragment",
            "method": "POST",
            "data": {"password": "never-report"},
            "headers": {
                "Authorization": "Bearer header-secret",
                "Cookie": "session=cookie-secret",
                "Content-Type": "application/json",
            },
        },
        "user": {"id": "opaque-id", "email": "person@example.test"},
        "extra": {"refresh_token": "refresh-secret", "message": "password=body-secret"},
        "message": "failed for person@example.test token=token-secret",
    }

    scrubbed = scrub_event(event, {})
    assert scrubbed is not None
    rendered = repr(scrubbed)
    for secret in (
        "private",
        "never-report",
        "header-secret",
        "cookie-secret",
        "refresh-secret",
        "body-secret",
        "token-secret",
        "person@example.test",
    ):
        assert secret not in rendered
    assert scrubbed["request"]["url"] == "https://api.example.test/path"
    assert "data" not in scrubbed["request"]
    assert "Authorization" not in scrubbed["request"]["headers"]
    assert scrubbed["user"]["id"] == "opaque-id"


@pytest.mark.db
@pytest.mark.redis
def test_api_error_capture_preserves_envelope_with_live_db_and_redis(
    db_session: Session, monkeypatch: Any
) -> None:
    db_session.execute(text("SELECT 1"))
    client = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=1.0)
    try:
        client.ping()
    except redis.RedisError as exc:
        pytest.fail(f"REQUIRE_REDIS=1 but Redis is unavailable: {exc}")

    reports: list[tuple[BaseException, dict[str, Any]]] = []

    def record(exception: BaseException, **kwargs: Any) -> None:
        reports.append((exception, kwargs))

    monkeypatch.setattr("app.api.error_handlers.capture_error", record)
    settings = Settings(
        app_env="test",
        error_tracking_enabled=True,
        sentry_dsn="https://public@example.invalid/1",
    )
    app = create_app(settings)
    router = APIRouter()

    @router.get("/_test/error")
    def fail() -> None:
        raise RuntimeError("password=hidden token=also-hidden")

    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as api:
        response = api.get("/_test/error", headers={"X-Request-ID": "err-db-redis-1"})

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "An unexpected error occurred.",
            "request_id": "err-db-redis-1",
            "details": None,
        }
    }
    assert len(reports) == 1
    assert reports[0][0].args[0] == "password=hidden token=also-hidden"
    assert reports[0][1]["request_id"] == "err-db-redis-1"


def test_worker_failure_is_reported_with_task_metadata(monkeypatch: Any) -> None:
    captured: list[tuple[BaseException, dict[str, Any]]] = []
    monkeypatch.setattr(
        "app.worker.celery_app.capture_error",
        lambda exception, **kwargs: captured.append((exception, kwargs)),
    )
    monkeypatch.setattr(
        "app.worker.celery_app.get_settings",
        lambda: Settings(app_env="test", sentry_dsn="https://public@example.invalid/1"),
    )
    task = SonaraTask()
    task.name = "uploads.process_upload"
    error = RuntimeError("transcode failed")
    task.on_failure(error, "task-123", (), {}, None)

    assert captured == [
        (
            error,
            {
                "settings": Settings(app_env="test", sentry_dsn="https://public@example.invalid/1"),
                "tags": {"component": "worker", "task_name": "uploads.process_upload"},
            },
        )
    ]


def test_http_error_edge_keeps_envelope_and_does_not_report(monkeypatch: Any) -> None:
    calls: list[BaseException] = []
    monkeypatch.setattr(
        "app.api.error_handlers.capture_error", lambda exc, **kwargs: calls.append(exc)
    )
    app = create_app(Settings(app_env="test"))
    router = APIRouter()

    @router.get("/_test/not-found")
    def not_found() -> None:
        raise HTTPException(status_code=404, detail="password=must-not-leak")

    app.include_router(router)
    with TestClient(app) as api:
        response = api.get("/_test/not-found", headers={"X-Request-ID": "err-http-404"})

    assert response.status_code == 404
    assert response.json()["error"] == {
        "code": "not_found",
        "message": "password=<redacted>",
        "request_id": "err-http-404",
        "details": None,
    }
    assert calls == []
