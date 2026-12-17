"""Structured logging, contextvar correlation, and sensitive-data redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from app.core.config import Settings

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

_STREAM_PATH_TOKEN_RE = re.compile(r"(/s/)([^/?#\s]+)")
_RAW_STREAM_TOKEN_RE = re.compile(r"\bv1\.[0-9]+\.[0-9]+\.[A-Za-z0-9_-]{16,}\b")
_AUTH_SCHEME_RE = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_SENSITIVE_QUERY_RE = re.compile(
    r"(?i)([?&](?:X-Amz-Signature|X-Amz-Credential|X-Amz-Security-Token|"
    r"Signature|AWSAccessKeyId|token|access_token|refresh_token|password|secret)=)"
    r"[^&\s\"'<>]+"
)
_SENSITIVE_KV_RE = re.compile(
    r"(?i)\b(password|password_hash|refresh_token|access_token|token|secret|"
    r"authorization|jwt_secret_key|stream_signing_secret|s3_secret_access_key|secret_key)"
    r"=(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_SENSITIVE_JSON_KV_RE = re.compile(
    r"(?i)([\"'](?:password|password_hash|refresh_token|access_token|token|secret|"
    r"authorization|jwt_secret_key|stream_signing_secret|s3_secret_access_key|secret_key)"
    r"[\"']\s*:\s*)(?:\"[^\"]*\"|'[^']*')"
)
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-])([A-Za-z0-9._%+-]*)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")

_request_id_var: ContextVar[str | None] = ContextVar("sonara_request_id", default=None)
_user_id_var: ContextVar[str | None] = ContextVar("sonara_user_id", default=None)
_method_var: ContextVar[str | None] = ContextVar("sonara_method", default=None)
_path_var: ContextVar[str | None] = ContextVar("sonara_path", default=None)
_task_id_var: ContextVar[str | None] = ContextVar("sonara_task_id", default=None)
_task_name_var: ContextVar[str | None] = ContextVar("sonara_task_name", default=None)

_SENTINEL = object()
_STRUCTURED_FIELDS = (
    "request_id",
    "user_id",
    "method",
    "path",
    "status",
    "duration_ms",
    "task_id",
    "task_name",
)


@dataclass(frozen=True)
class LogContextTokens:
    request_id: Token[str | None] | None = None
    user_id: Token[str | None] | None = None
    method: Token[str | None] | None = None
    path: Token[str | None] | None = None
    task_id: Token[str | None] | None = None
    task_name: Token[str | None] | None = None


def sanitize_request_id(raw: str | None) -> str | None:
    """Return a validated X-Request-ID value, or None if missing/unsafe."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned or _REQUEST_ID_RE.fullmatch(cleaned) is None:
        return None
    return cleaned


def resolve_request_id(raw: str | None) -> str:
    """Validate an incoming X-Request-ID header or generate a fresh UUIDv4."""
    return sanitize_request_id(raw) or str(uuid4())


def get_request_id() -> str | None:
    return _request_id_var.get()


def get_log_user_id() -> str | None:
    return _user_id_var.get()


def set_log_user_id(user_id: str | None) -> Token[str | None]:
    return _user_id_var.set(user_id)


def get_log_context() -> dict[str, str]:
    """Return currently bound non-empty correlation fields."""
    values = {
        "request_id": _request_id_var.get(),
        "user_id": _user_id_var.get(),
        "method": _method_var.get(),
        "path": _path_var.get(),
        "task_id": _task_id_var.get(),
        "task_name": _task_name_var.get(),
    }
    return {key: value for key, value in values.items() if value is not None}


def bind_log_context(
    *,
    request_id: str | None | object = _SENTINEL,
    user_id: str | None | object = _SENTINEL,
    method: str | None | object = _SENTINEL,
    path: str | None | object = _SENTINEL,
    task_id: str | None | object = _SENTINEL,
    task_name: str | None | object = _SENTINEL,
) -> LogContextTokens:
    """Bind supplied correlation fields into contextvars and return reset tokens."""
    return LogContextTokens(
        request_id=(
            _request_id_var.set(request_id if isinstance(request_id, str) else None)
            if request_id is not _SENTINEL
            else None
        ),
        user_id=(
            _user_id_var.set(user_id if isinstance(user_id, str) else None)
            if user_id is not _SENTINEL
            else None
        ),
        method=(
            _method_var.set(method if isinstance(method, str) else None)
            if method is not _SENTINEL
            else None
        ),
        path=(
            _path_var.set(path if isinstance(path, str) else None)
            if path is not _SENTINEL
            else None
        ),
        task_id=(
            _task_id_var.set(task_id if isinstance(task_id, str) else None)
            if task_id is not _SENTINEL
            else None
        ),
        task_name=(
            _task_name_var.set(task_name if isinstance(task_name, str) else None)
            if task_name is not _SENTINEL
            else None
        ),
    )


def reset_log_context(tokens: LogContextTokens) -> None:
    """Restore contextvars using tokens returned by `bind_log_context`."""
    if tokens.task_name is not None:
        _task_name_var.reset(tokens.task_name)
    if tokens.task_id is not None:
        _task_id_var.reset(tokens.task_id)
    if tokens.path is not None:
        _path_var.reset(tokens.path)
    if tokens.method is not None:
        _method_var.reset(tokens.method)
    if tokens.user_id is not None:
        _user_id_var.reset(tokens.user_id)
    if tokens.request_id is not None:
        _request_id_var.reset(tokens.request_id)


@contextmanager
def log_context(
    *,
    request_id: str | None | object = _SENTINEL,
    user_id: str | None | object = _SENTINEL,
    method: str | None | object = _SENTINEL,
    path: str | None | object = _SENTINEL,
    task_id: str | None | object = _SENTINEL,
    task_name: str | None | object = _SENTINEL,
) -> Iterator[None]:
    """Context manager binding and restoring log correlation fields."""
    tokens = bind_log_context(
        request_id=request_id,
        user_id=user_id,
        method=method,
        path=path,
        task_id=task_id,
        task_name=task_name,
    )
    try:
        yield
    finally:
        reset_log_context(tokens)


def redact_sensitive_text(text: str) -> str:
    """Mask tokens, credentials, presigned query params, and full emails in log strings."""
    if not text:
        return text
    redacted = _STREAM_PATH_TOKEN_RE.sub(r"\1<redacted>", text)
    redacted = _RAW_STREAM_TOKEN_RE.sub("v1.<redacted>", redacted)
    redacted = _AUTH_SCHEME_RE.sub(r"\1 <redacted>", redacted)
    redacted = _JWT_RE.sub("<redacted-jwt>", redacted)
    redacted = _SENSITIVE_QUERY_RE.sub(r"\1<redacted>", redacted)
    redacted = _SENSITIVE_KV_RE.sub(r"\1=<redacted>", redacted)
    redacted = _SENSITIVE_JSON_KV_RE.sub(r'\1"<redacted>"', redacted)
    return _EMAIL_RE.sub(r"\1***@\3", redacted)


def _extract_record_fields(record: logging.LogRecord) -> dict[str, object]:
    ctx = get_log_context()
    fields: dict[str, object] = {}
    for key in _STRUCTURED_FIELDS:
        value = getattr(record, key, None)
        if value is None:
            value = ctx.get(key)
        if value is not None:
            fields[key] = value
    return fields


class ContextLogFilter(logging.Filter):
    """Attach active request/task correlation fields to every emitted LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        ctx = get_log_context()
        for key, value in ctx.items():
            if getattr(record, key, None) is None:
                setattr(record, key, value)
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per line with structured context and redacted text."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        payload.update(_extract_record_fields(record))
        if record.exc_info:
            payload["exc_info"] = redact_sensitive_text(self.formatException(record.exc_info))
        if record.stack_info:
            payload["stack_info"] = redact_sensitive_text(self.formatStack(record.stack_info))
        return json.dumps(payload, default=str)


class ConsoleFormatter(logging.Formatter):
    """Human-readable console formatter with redacted messages and correlation tags."""

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, self.datefmt)
        message = redact_sensitive_text(record.getMessage())
        fields = _extract_record_fields(record)
        tag_keys = ("request_id", "user_id", "task_id", "task_name")
        tags = [f"{key}={fields[key]}" for key in tag_keys if key in fields]
        suffix = f" [{' '.join(tags)}]" if tags else ""
        line = f"{ts} {record.levelname:<7} {record.name}: {message}{suffix}"
        if record.exc_info:
            line = f"{line}\n{redact_sensitive_text(self.formatException(record.exc_info))}"
        if record.stack_info:
            line = f"{line}\n{redact_sensitive_text(self.formatStack(record.stack_info))}"
        return line


def configure_logging(settings: Settings) -> None:
    """Configure root stdout logging (console or JSON lines) and unify uvicorn loggers."""
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(ContextLogFilter())
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(ConsoleFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.log_level.upper())

    for name in ("uvicorn", "uvicorn.error"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True

    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = True
    access_logger.setLevel(logging.WARNING)
