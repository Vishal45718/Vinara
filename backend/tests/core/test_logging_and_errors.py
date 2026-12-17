"""Unit and integration tests for structured logging, redaction, request IDs, and errors (T38)."""

from __future__ import annotations

import io
import json
import logging
import os
from collections.abc import Generator
from typing import Any
from uuid import UUID, uuid4

import pytest
import redis
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.errors import (
    AuthenticationError,
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
    QueueError,
    RateLimitError,
    ServiceUnavailableError,
    StorageError,
    ValidationError,
)
from app.core.logging import (
    ConsoleFormatter,
    ContextLogFilter,
    JsonFormatter,
    bind_log_context,
    configure_logging,
    get_log_context,
    get_request_id,
    log_context,
    redact_sensitive_text,
    reset_log_context,
    resolve_request_id,
    sanitize_request_id,
)
from app.core.middleware import RequestContextMiddleware
from app.main import create_app
from app.modules.uploads.queue import CeleryProcessingQueue
from app.worker.celery_app import celery_app
from app.worker.queues import PROCESS_UPLOAD_TASK_NAME, QUEUE_TRANSCODE
from app.worker.tasks import ping, process_upload

REGISTER = "/api/v1/auth/register"
ME = "/api/v1/users/me"
PASSWORD = "velvet-horizon-92"


@pytest.fixture(autouse=True)
def _restore_root_logging() -> Generator[None, None, None]:
    root = logging.getLogger()
    old_handlers = root.handlers[:]
    old_level = root.level
    try:
        yield
    finally:
        root.handlers[:] = old_handlers
        root.setLevel(old_level)


# ---------------------------------------------------------------- request_id & contextvars
def test_sanitize_and_resolve_request_id() -> None:
    assert sanitize_request_id("  req-123_abc:1.0  ") == "req-123_abc:1.0"
    assert sanitize_request_id("") is None
    assert sanitize_request_id("   ") is None
    assert sanitize_request_id(None) is None
    assert sanitize_request_id("bad\nlog-injection") is None
    assert sanitize_request_id("bad value with spaces") is None
    assert sanitize_request_id("x" * 129) is None

    assert resolve_request_id("trace-42") == "trace-42"
    generated = resolve_request_id("bad\rinjection")
    assert str(UUID(generated)) == generated


def test_log_context_bind_nest_and_reset() -> None:
    assert get_request_id() is None
    assert get_log_context() == {}

    outer = bind_log_context(request_id="req-outer", method="GET", path="/a")
    try:
        assert get_request_id() == "req-outer"
        assert get_log_context() == {"request_id": "req-outer", "method": "GET", "path": "/a"}
        with log_context(request_id="req-inner", user_id="user-1"):
            assert get_log_context() == {
                "request_id": "req-inner",
                "user_id": "user-1",
                "method": "GET",
                "path": "/a",
            }
        assert get_log_context() == {"request_id": "req-outer", "method": "GET", "path": "/a"}
    finally:
        reset_log_context(outer)

    assert get_log_context() == {}


# ---------------------------------------------------------------- redaction & formatters
def test_redact_sensitive_text_masks_secrets_and_preserves_prose() -> None:
    jwt_tok = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signaturepart12345"
    stream_url = "https://cdn.example.com/s/v1.1700000000.320.abcdef1234567890abcd/media/1/v1/aac/master.m3u8"
    presigned_url = (
        "https://minio.local:9000/sonara-originals/originals/1/v1/source.flac"
        "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=minioadmin%2F2026%2Fus-east-1"
        "&X-Amz-Signature=deadbeefcafebabe"
    )
    sample = (
        f"Authorization: Bearer {jwt_tok}; raw={jwt_tok}; stream={stream_url}; "
        f"upload={presigned_url}; password=super-secret-pass; "
        '{"refresh_token": "rtok-12345"}; user=ada.lovelace@example.com'
    )
    redacted = redact_sensitive_text(sample)

    assert jwt_tok not in redacted
    assert "abcdef1234567890abcd" not in redacted
    assert "deadbeefcafebabe" not in redacted
    assert "minioadmin%2F2026" not in redacted
    assert "super-secret-pass" not in redacted
    assert "rtok-12345" not in redacted
    assert "ada.lovelace@example.com" not in redacted
    assert "Bearer <redacted>" in redacted
    assert "<redacted-jwt>" in redacted
    assert "/s/<redacted>/media/" in redacted
    assert "X-Amz-Signature=<redacted>" in redacted
    assert "password=<redacted>" in redacted
    assert '"refresh_token": "<redacted>"' in redacted
    assert "a***@example.com" in redacted
    # Prose mentioning "password" without assignment is left intact.
    assert redact_sensitive_text("Incorrect email or password.") == "Incorrect email or password."


def test_json_and_console_formatters_emit_expected_fields_and_redact_exc_info() -> None:
    stream = io.StringIO()
    settings = Settings(app_env="test", log_format="json", log_level="INFO")
    configure_logging(settings)
    root = logging.getLogger()
    handler = root.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)
    assert any(isinstance(f, ContextLogFilter) for f in handler.filters)
    assert isinstance(handler.formatter, JsonFormatter)

    test_logger = logging.getLogger("app.tests.sample")
    with log_context(request_id="req-json-1", user_id="u-7", method="POST", path="/api/v1/login"):
        test_logger.info(
            "login attempt for ada@example.com token=secret_tok_99",
            extra={"status": 200, "duration_ms": 0.0},
        )
        try:
            raise RuntimeError("boom password=topsecret")
        except RuntimeError:
            test_logger.exception("failed with Bearer my-secret-jwt-value")

    lines = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
    assert len(lines) == 2

    first = lines[0]
    assert first["level"] == "INFO"
    assert first["logger"] == "app.tests.sample"
    assert first["request_id"] == "req-json-1"
    assert first["user_id"] == "u-7"
    assert first["method"] == "POST"
    assert first["path"] == "/api/v1/login"
    assert first["status"] == 200
    assert first["duration_ms"] == 0.0
    assert "ada@example.com" not in first["message"]
    assert "secret_tok_99" not in first["message"]
    assert "a***@example.com" in first["message"]
    assert "ts" in first

    second = lines[1]
    assert second["level"] == "ERROR"
    assert "my-secret-jwt-value" not in second["message"]
    assert "topsecret" not in second["exc_info"]
    assert "password=<redacted>" in second["exc_info"]

    # Console mode also redacts and renders tags.
    console_stream = io.StringIO()
    configure_logging(Settings(app_env="test", log_format="console", log_level="INFO"))
    c_handler = logging.getLogger().handlers[0]
    assert isinstance(c_handler, logging.StreamHandler)
    c_handler.setStream(console_stream)
    assert isinstance(c_handler.formatter, ConsoleFormatter)
    with log_context(request_id="req-console-2", task_id="tid-1", task_name="system.ping"):
        test_logger.info("hello password=xyz")
    console_out = console_stream.getvalue()
    assert "xyz" not in console_out
    assert "request_id=req-console-2" in console_out
    assert "task_id=tid-1" in console_out


# ---------------------------------------------------------------- middleware & error handlers
def _make_test_app(*, log_format: str = "json") -> tuple[Any, io.StringIO]:
    app = create_app(
        Settings(app_env="test", log_format=log_format, log_level="INFO")  # type: ignore[arg-type]
    )
    stream = io.StringIO()
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)

    router = APIRouter(prefix="/_test")

    class Payload(BaseModel):
        count: int
        secret_note: str

    @router.get("/ok")
    def ok_route() -> dict[str, str]:
        return {"ok": "yes"}

    @router.get("/domain/{kind}")
    def domain_route(kind: str) -> None:
        mapping: dict[str, DomainError] = {
            "bad": DomainError("Bad input.", code="bad_custom"),
            "auth": AuthenticationError(),
            "perm": PermissionDeniedError(),
            "not_found": NotFoundError(),
            "conflict": ConflictError(),
            "validation": ValidationError("Invalid field."),
            "rate": RateLimitError(headers={"Retry-After": "60"}),
            "unavailable": ServiceUnavailableError(),
            "storage": StorageError(),
            "queue": QueueError(),
        }
        raise mapping[kind]

    @router.post("/validate")
    def validate_route(body: Payload) -> dict[str, int]:
        return {"count": body.count}

    @router.get("/boom")
    def boom_route() -> None:
        raise RuntimeError("sensitive database password=dbpass123")

    app.include_router(router)
    return app, stream


def test_request_id_echo_sanitization_and_json_access_logs() -> None:
    app, stream = _make_test_app(log_format="json")
    with TestClient(app) as client:
        ok_resp = client.get(
            "/_test/ok?token=query-secret-123", headers={"X-Request-ID": "req-abc"}
        )
        assert ok_resp.status_code == 200
        assert ok_resp.headers["x-request-id"] == "req-abc"

        # Unsafe header is replaced with generated UUIDv4.
        bad_id_resp = client.get("/health", headers={"X-Request-ID": "bad\nforged-line"})
        assert bad_id_resp.status_code == 200
        generated = bad_id_resp.headers["x-request-id"]
        assert generated != "bad\nforged-line"
        assert str(UUID(generated)) == generated

    entries = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
    access_logs = [e for e in entries if e["logger"] == "app.core.middleware"]
    assert len(access_logs) == 2
    assert access_logs[0]["request_id"] == "req-abc"
    assert access_logs[0]["method"] == "GET"
    assert access_logs[0]["path"] == "/_test/ok"
    assert "query-secret-123" not in json.dumps(access_logs[0])
    assert access_logs[0]["status"] == 200
    assert isinstance(access_logs[0]["duration_ms"], float)
    assert access_logs[1]["request_id"] == generated
    assert access_logs[1]["path"] == "/health"


def test_all_domain_validation_http_and_unhandled_errors_return_envelope() -> None:
    app, stream = _make_test_app(log_format="json")
    expected_cases = [
        ("bad", 400, "bad_custom"),
        ("auth", 401, "unauthenticated"),
        ("perm", 403, "forbidden"),
        ("not_found", 404, "not_found"),
        ("conflict", 409, "conflict"),
        ("validation", 422, "validation_error"),
        ("rate", 429, "rate_limited"),
        ("unavailable", 503, "service_unavailable"),
        ("storage", 503, "storage_unavailable"),
        ("queue", 503, "queue_unavailable"),
    ]
    with TestClient(app, raise_server_exceptions=False) as client:
        for kind, status_code, code in expected_cases:
            resp = client.get(f"/_test/domain/{kind}", headers={"X-Request-ID": f"req-{kind}"})
            assert resp.status_code == status_code
            assert resp.headers["x-request-id"] == f"req-{kind}"
            assert resp.json()["error"]["code"] == code
            assert resp.json()["error"]["request_id"] == f"req-{kind}"
            if kind == "rate":
                assert resp.headers["retry-after"] == "60"

        # Unknown route -> 404 envelope, wrong method -> 405 envelope with Allow header.
        missing = client.get("/api/v1/does-not-exist")
        assert missing.status_code == 404
        assert missing.headers["x-request-id"]
        assert missing.json() == {
            "error": {
                "code": "not_found",
                "message": "Not Found",
                "request_id": missing.headers["x-request-id"],
                "details": None,
            }
        }

        wrong_method = client.post("/health", headers={"X-Request-ID": "req-405"})
        assert wrong_method.status_code == 405
        assert wrong_method.headers["x-request-id"] == "req-405"
        assert "allow" in wrong_method.headers
        assert wrong_method.json()["error"]["code"] == "method_not_allowed"

        # Validation error excludes raw submitted values.
        bad_val = client.post(
            "/_test/validate",
            json={"count": "not-an-int", "secret_note": "raw-secret-input"},
            headers={"X-Request-ID": "req-422"},
        )
        assert bad_val.status_code == 422
        assert bad_val.headers["x-request-id"] == "req-422"
        val_body = bad_val.json()["error"]
        assert val_body["code"] == "validation_error"
        assert "raw-secret-input" not in bad_val.text
        assert all("input" not in item for item in val_body["details"])

        # Malformed JSON body -> 422 envelope.
        bad_json = client.post(
            "/_test/validate",
            content=b"{not valid json",
            headers={"Content-Type": "application/json", "X-Request-ID": "req-json-bad"},
        )
        assert bad_json.status_code == 422
        assert bad_json.json()["error"]["code"] == "validation_error"
        assert bad_json.json()["error"]["request_id"] == "req-json-bad"

        # Unhandled exception -> 500 envelope with no stack trace or leaked secrets.
        boom = client.get("/_test/boom", headers={"X-Request-ID": "req-boom"})
        assert boom.status_code == 500
        assert boom.headers["x-request-id"] == "req-boom"
        assert boom.json() == {
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred.",
                "request_id": "req-boom",
                "details": None,
            }
        }
        assert "Traceback" not in boom.text
        assert "RuntimeError" not in boom.text
        assert "dbpass123" not in boom.text

    entries = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
    warning_logs = [
        e for e in entries if e["logger"] == "app.api.error_handlers" and e["level"] == "WARNING"
    ]
    assert len(warning_logs) == 3
    unhandled_logs = [
        e for e in entries if e["logger"] == "app.api.error_handlers" and e["level"] == "ERROR"
    ]
    assert len(unhandled_logs) == 1
    assert unhandled_logs[0]["request_id"] == "req-boom"
    assert unhandled_logs[0]["method"] == "GET"
    assert unhandled_logs[0]["path"] == "/_test/boom"
    assert "dbpass123" not in unhandled_logs[0]["exc_info"]
    assert "password=<redacted>" in unhandled_logs[0]["exc_info"]


@pytest.mark.anyio
async def test_middleware_passes_non_http_scopes_through() -> None:
    seen: list[str] = []

    async def dummy_app(scope: Any, _receive: Any, _send: Any) -> None:
        seen.append(scope["type"])

    middleware = RequestContextMiddleware(dummy_app)
    await middleware({"type": "lifespan"}, None, None)  # type: ignore[arg-type]
    assert seen == ["lifespan"]


# ---------------------------------------------------------------- Celery propagation
def test_celery_queue_and_task_propagate_request_id_and_json_logs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict[str, Any]] = []

    def _fake_send_task(
        name: str, *, args: list[str], queue: str, headers: dict[str, str] | None = None
    ) -> None:
        sent.append({"name": name, "args": args, "queue": queue, "headers": headers})

    monkeypatch.setattr(celery_app, "send_task", _fake_send_task)
    asset_id = uuid4()
    with log_context(request_id="req-upload-77"):
        CeleryProcessingQueue().enqueue_process_upload(asset_id)

    assert sent == [
        {
            "name": PROCESS_UPLOAD_TASK_NAME,
            "args": [str(asset_id)],
            "queue": QUEUE_TRANSCODE,
            "headers": {"x-request-id": "req-upload-77"},
        }
    ]

    # Worker execution binds task_id, task_name, and sanitized x-request-id.
    stream = io.StringIO()
    configure_logging(Settings(app_env="test", log_format="json", log_level="INFO"))
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)

    class _FakeSession:
        def rollback(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr("app.worker.tasks.task_session", lambda: _DummyCtx(_FakeSession()))
    monkeypatch.setattr(
        "app.worker.tasks.process_uploaded_asset",
        lambda _s, _st, parsed_id: {"asset_id": str(parsed_id), "status": "ok"},
    )
    assert get_log_context() == {}
    res = process_upload.apply(
        args=[str(asset_id)], headers={"x-request-id": "req-upload-77"}
    ).get()
    assert res == {"asset_id": str(asset_id), "status": "ok"}
    assert get_log_context() == {}

    entries = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
    task_entries = [e for e in entries if e["logger"] == "app.worker.celery_app"]
    assert len(task_entries) == 2
    for entry in task_entries:
        assert entry["request_id"] == "req-upload-77"
        assert entry["task_name"] == PROCESS_UPLOAD_TASK_NAME
        assert entry["task_id"]

    # Unsafe x-request-id header in Celery is ignored cleanly.
    ping.apply(headers={"x-request-id": "bad\nheader"}).get()
    assert get_log_context() == {}


class _DummyCtx:
    def __init__(self, obj: Any) -> None:
        self._obj = obj

    def __enter__(self) -> Any:
        return self._obj

    def __exit__(self, *_args: Any) -> None:
        return None


# ---------------------------------------------------------------- DB + Redis integration
@pytest.mark.db
def test_authenticated_request_logs_user_id_and_redacts_secrets(
    db_client: TestClient,
) -> None:
    stream = io.StringIO()
    configure_logging(Settings(app_env="test", log_format="json", log_level="INFO"))
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)

    reg = db_client.post(
        REGISTER,
        json={"email": "traceuser@example.test", "password": PASSWORD, "display_name": "Trace"},
        headers={"X-Request-ID": "req-reg-1"},
    )
    assert reg.status_code == 201
    assert reg.headers["x-request-id"] == "req-reg-1"
    user_id = reg.json()["user"]["id"]
    token = reg.json()["access_token"]

    me = db_client.get(
        ME,
        headers={"Authorization": f"Bearer {token}", "X-Request-ID": "req-me-1"},
    )
    assert me.status_code == 200
    assert me.headers["x-request-id"] == "req-me-1"

    raw_output = stream.getvalue()
    assert PASSWORD not in raw_output
    assert token not in raw_output
    assert "traceuser@example.test" not in raw_output

    entries = [json.loads(line) for line in raw_output.strip().splitlines()]
    me_access = [
        e
        for e in entries
        if e["logger"] == "app.core.middleware" and e.get("request_id") == "req-me-1"
    ]
    assert len(me_access) == 1
    assert me_access[0]["user_id"] == user_id
    assert me_access[0]["method"] == "GET"
    assert me_access[0]["path"] == ME
    assert me_access[0]["status"] == 200


@pytest.mark.redis
def test_celery_enqueue_writes_request_id_header_to_redis_message() -> None:
    settings = get_settings()
    client = redis.Redis.from_url(settings.celery_broker_url, socket_connect_timeout=1.0)
    try:
        client.ping()
    except redis.RedisError as exc:
        reason = f"Redis not reachable at {settings.celery_broker_url}: {exc}"
        if os.environ.get("REQUIRE_REDIS") == "1":
            pytest.fail(f"REQUIRE_REDIS=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run Redis tests")

    client.delete(QUEUE_TRANSCODE)
    try:
        with log_context(request_id="req-redis-55"):
            CeleryProcessingQueue().enqueue_process_upload(uuid4())
        raw_msg = client.lpop(QUEUE_TRANSCODE)
        assert raw_msg is not None
        envelope = json.loads(raw_msg.decode("utf-8"))
        assert envelope["headers"]["x-request-id"] == "req-redis-55"
    finally:
        client.delete(QUEUE_TRANSCODE)
