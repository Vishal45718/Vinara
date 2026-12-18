"""ASGI request correlation and structured HTTP access-logging middleware."""

from __future__ import annotations

import logging
import time
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import (
    bind_log_context,
    reset_log_context,
    resolve_request_id,
    set_log_user_id,
)

logger = logging.getLogger(__name__)


def _extract_raw_request_id(scope: Scope) -> str | None:
    raw_headers = scope.get("headers")
    if not raw_headers:
        return None
    for raw_name, raw_value in raw_headers:
        if bytes(raw_name).lower() == b"x-request-id":
            return bytes(raw_value).decode("latin-1")
    return None


class RequestContextMiddleware:
    """Bind X-Request-ID + method/path contextvars, echo X-Request-ID, and log requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = resolve_request_id(_extract_raw_request_id(scope))
        method = str(scope.get("method", ""))
        path = str(scope.get("path", ""))
        state: dict[str, Any] = scope.setdefault("state", {})
        state["request_id"] = request_id

        tokens = bind_log_context(request_id=request_id, method=method, path=path)
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "no-referrer")
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            status_code = 500
            raise
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            raw_user_id = state.get("user_id")
            user_id = str(raw_user_id) if raw_user_id is not None else None
            if user_id is not None:
                set_log_user_id(user_id)
            level = (
                logging.ERROR
                if status_code >= 500 and status_code != 503
                else logging.WARNING
                if status_code in {429, 503}
                else logging.INFO
            )
            logger.log(
                level,
                "%s %s -> %s (%.2fms)",
                method,
                path,
                status_code,
                duration_ms,
                extra={
                    "request_id": request_id,
                    "user_id": user_id,
                    "method": method,
                    "path": path,
                    "status": status_code,
                    "duration_ms": duration_ms,
                },
            )
            reset_log_context(tokens)
