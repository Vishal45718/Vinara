"""Fixed-window limits, quota, fail policy, and HTTP-envelope tests (T41)."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from uuid import uuid4

import pytest
import redis
from fastapi import APIRouter, Depends, Request
from fastapi.testclient import TestClient

from app.api.rate_limits import enforce_auth_rate_limit, user_rate_limit
from app.core.config import Settings
from app.core.errors import RateLimitError, ServiceUnavailableError
from app.core.ratelimit import (
    consume_limit,
    enforce_limit,
    enforce_upload_quota,
)
from app.main import create_app
from app.modules.auth.deps import get_current_user

REGISTER = "/api/v1/auth/register"


@pytest.mark.redis
def test_fixed_window_is_independent_per_user_and_resets_with_fake_clock() -> None:
    client = redis.Redis.from_url("redis://localhost:6379/0", socket_connect_timeout=1.0)
    namespace = f"test-ratelimit-{uuid4()}"
    try:
        assert (
            consume_limit(client, key=f"{namespace}:user-a", limit=1, window_seconds=60, now=120)
            is None
        )
        assert (
            consume_limit(client, key=f"{namespace}:user-b", limit=1, window_seconds=60, now=120)
            is None
        )
        blocked = consume_limit(
            client, key=f"{namespace}:user-a", limit=1, window_seconds=60, now=120
        )
        assert blocked is not None and 1 <= blocked <= 60
        assert (
            consume_limit(client, key=f"{namespace}:user-a", limit=1, window_seconds=60, now=180)
            is None
        )
    finally:
        for key in client.scan_iter(f"sonara:limit:{namespace}:*"):
            client.delete(key)
        client.close()


@pytest.mark.redis
def test_auth_rate_limit_returns_common_429_envelope_and_retry_after() -> None:
    app = create_app(Settings(app_env="test", rate_limits_enabled=True, auth_rate_limit_requests=1))
    router = APIRouter()

    @router.get("/_test/auth-limit", dependencies=[Depends(enforce_auth_rate_limit)])
    def limited() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router)
    host_hash = hashlib.sha256(b"testclient").hexdigest()
    with TestClient(app) as client:
        try:
            assert client.get("/_test/auth-limit").status_code == 200
            response = client.get("/_test/auth-limit", headers={"X-Forwarded-For": "8.8.8.8"})
            assert response.status_code == 429
            assert int(response.headers["Retry-After"]) >= 1
            assert response.json()["error"]["code"] == "rate_limited"
            assert response.json()["error"]["details"] is None
        finally:
            for key in client.app.state.rate_limit_redis.scan_iter(
                f"sonara:limit:auth:{host_hash}:*"
            ):
                client.app.state.rate_limit_redis.delete(key)
            client.app.state.rate_limit_redis.close()


@pytest.mark.redis
def test_user_limit_is_independent_between_users() -> None:
    app = create_app(
        Settings(app_env="test", rate_limits_enabled=True, user_write_rate_limit_requests=1)
    )
    router = APIRouter()

    @router.post("/_test/user-limit", dependencies=[Depends(user_rate_limit("write"))])
    def limited() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router)

    def resolve_user(request: Request) -> SimpleNamespace:
        return SimpleNamespace(id=request.headers["x-test-user"])

    app.dependency_overrides[get_current_user] = resolve_user
    with TestClient(app) as client:
        try:
            path = "/_test/user-limit"
            assert client.post(path, headers={"X-Test-User": "user-a"}).status_code == 200
            assert client.post(path, headers={"X-Test-User": "user-b"}).status_code == 200
            blocked = client.post(path, headers={"X-Test-User": "user-a"})
            assert blocked.status_code == 429
            for user_id in ("user-a", "user-b"):
                for key in client.app.state.rate_limit_redis.scan_iter(
                    f"sonara:limit:write:{user_id}:*"
                ):
                    client.app.state.rate_limit_redis.delete(key)
        finally:
            client.app.state.rate_limit_redis.close()


@pytest.mark.redis
def test_authenticated_profile_writes_are_limited_per_user(db_client: TestClient) -> None:
    db_client.app.state.settings.rate_limits_enabled = True
    db_client.app.state.settings.user_write_rate_limit_requests = 1
    registered = db_client.post(
        REGISTER,
        json={
            "email": f"{uuid4()}@example.test",
            "password": "tangerine-orbit-47",
            "display_name": "Limit Test",
        },
    )
    assert registered.status_code == 201
    user = registered.json()["user"]
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    path = "/api/v1/users/me"
    try:
        first = db_client.patch(path, json={"display_name": "First update"}, headers=headers)
        assert first.status_code == 200
        blocked = db_client.patch(path, json={"display_name": "Second update"}, headers=headers)
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) >= 1
        assert blocked.json()["error"]["code"] == "rate_limited"
    finally:
        client = db_client.app.state.rate_limit_redis
        for key in client.scan_iter(f"sonara:limit:write:{user['id']}:*"):
            client.delete(key)
        client.close()


@pytest.mark.redis
def test_artist_upload_daily_count_and_bytes_quota() -> None:
    settings = Settings(
        app_env="test",
        rate_limits_enabled=True,
        artist_daily_upload_limit=1,
        artist_daily_upload_bytes_limit=100,
    )
    app = create_app(settings)
    user_id = uuid4()
    request = Request({"type": "http", "app": app, "client": ("127.0.0.1", 80)})
    client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)
    app.state.rate_limit_redis = client
    keys = [
        f"sonara:quota:uploads:{user_id}:*",
        f"sonara:quota:upload_bytes:{user_id}:*",
    ]
    try:
        enforce_upload_quota(request, str(user_id), 80)  # type: ignore[arg-type]
        with pytest.raises(RateLimitError) as exc:
            enforce_upload_quota(request, str(user_id), 30)  # type: ignore[arg-type]
        assert exc.value.headers is not None
        assert 1 <= int(exc.value.headers["Retry-After"]) <= 86400
    finally:
        for pattern in keys:
            for key in client.scan_iter(pattern):
                client.delete(key)
        client.close()


def test_rate_limit_redis_failure_fails_closed_for_auth_and_open_for_user_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(Settings(app_env="test", rate_limits_enabled=True))
    request = Request({"type": "http", "app": app, "client": ("127.0.0.1", 80)})

    class BrokenRedis:
        def eval(self, *_args: object) -> None:
            raise redis.ConnectionError("offline")

    app.state.rate_limit_redis = BrokenRedis()
    with pytest.raises(ServiceUnavailableError):
        enforce_auth_rate_limit(request)
    enforce_limit(request, category="write", subject="user-1", fail_closed=False)

    app.state.settings.rate_limits_enabled = False
    monkeypatch.setattr("app.core.ratelimit._redis", lambda _request: BrokenRedis())
    enforce_auth_rate_limit(request)
