"""ASGI middleware recording bounded-label Prometheus HTTP request metrics."""

from __future__ import annotations

import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.modules.observability.service import record_http_request


def _resolve_route_template(scope: Scope) -> str:
    route = scope.get("route")
    path_template = getattr(route, "path", None)
    if isinstance(path_template, str) and path_template:
        return path_template
    return "unmatched"


class MetricsMiddleware:
    """Measure HTTP request latency and status classes using Starlette route templates."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", ""))
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            status_code = 500
            raise
        finally:
            duration = time.perf_counter() - started
            record_http_request(
                method=method,
                route=_resolve_route_template(scope),
                status_code=status_code,
                duration_seconds=duration,
            )
