"""Optional Sentry-compatible error reporting with defensive event scrubbing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

import sentry_sdk
from sentry_sdk.types import Event, Hint

from app.core.config import Settings
from app.core.logging import get_log_context, redact_sensitive_text

_SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "cookies",
    "email",
    "ip_address",
    "remote_addr",
    "username",
    "password",
    "password_hash",
    "refresh_token",
    "access_token",
    "token",
    "secret",
    "secret_key",
    "set-cookie",
}


def scrub_event(event: Event, hint: Hint) -> Event | None:
    """Remove request payloads and scrub identifying credentials from a Sentry event."""
    del hint
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("data", None)
        request.pop("cookies", None)
        request.pop("env", None)
        request.pop("client_ip", None)
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {
                key: _scrub(value, str(key))
                for key, value in headers.items()
                if str(key).lower() in {"content-type", "accept"}
            }
        url = request.get("url")
        if isinstance(url, str):
            parts = urlsplit(url)
            request["url"] = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))

    user = event.get("user")
    if isinstance(user, dict):
        event["user"] = {"id": user["id"]} if isinstance(user.get("id"), str) else {}
    return cast(Event, _scrub(event))


def _scrub(value: Any, key: str | None = None) -> Any:
    if key is not None and key.lower() in _SENSITIVE_KEYS:
        return "<redacted>"
    if isinstance(value, str):
        if key is not None and key.lower() in {"url", "uri"}:
            parts = urlsplit(value)
            if parts.scheme and parts.netloc:
                value = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {
            str(name): _scrub(item, str(name))
            for name, item in value.items()
            if str(name).lower() not in {"vars", "local_variables"}
        }
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub(item) for item in value)
    return value


def initialize_error_tracking(settings: Settings) -> bool:
    """Initialize the SDK only when enabled and configured; return whether it is active."""
    if not settings.error_tracking_enabled or not settings.sentry_dsn.strip():
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn.strip(),
        environment=settings.app_env,
        release=settings.app_version,
        max_request_body_size="never",
        data_collection={"user_info": False, "http_bodies": []},
        before_send=scrub_event,
        default_integrations=False,
        traces_sample_rate=0.0,
    )
    return True


def capture_error(
    exception: BaseException,
    *,
    settings: Settings,
    request_id: str | None = None,
    user_id: str | None = None,
    tags: Mapping[str, str] | None = None,
) -> None:
    """Report an exception with only opaque correlation identifiers and bounded tags."""
    if not settings.error_tracking_enabled or not settings.sentry_dsn.strip():
        return
    context = get_log_context()
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("environment", settings.app_env)
        scope.set_tag("release", settings.app_version)
        effective_request_id = request_id or context.get("request_id")
        effective_user_id = user_id or context.get("user_id")
        task_id = context.get("task_id")
        if effective_request_id:
            scope.set_tag("request_id", effective_request_id)
        if effective_user_id:
            scope.set_user({"id": effective_user_id})
        if task_id:
            scope.set_tag("task_id", task_id)
        if tags:
            for key, value in tags.items():
                if key.lower() not in _SENSITIVE_KEYS:
                    scope.set_tag(key, redact_sensitive_text(value))
        sentry_sdk.capture_exception(exception)
