"""Prometheus `/metrics` endpoint protected by settings and network/bearer auth."""

from __future__ import annotations

import hmac
import ipaddress

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST

from app.core.config import Settings
from app.core.errors import AuthenticationError, NotFoundError, PermissionDeniedError
from app.modules.observability.service import render_metrics

router = APIRouter(tags=["observability"])


def _is_internal_client(host: str | None) -> bool:
    if not host:
        return False
    try:
        addr = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return addr.is_loopback or addr.is_private


def _authorize_metrics_request(request: Request, settings: Settings) -> None:
    if not settings.metrics_enabled:
        raise NotFoundError("Resource not found.")

    expected_token = settings.metrics_bearer_token.strip()
    if expected_token:
        auth_header = request.headers.get("authorization", "")
        scheme, _, supplied = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not supplied.strip():
            raise AuthenticationError(
                "A valid metrics bearer token is required.",
                code="invalid_metrics_token",
            )
        if not hmac.compare_digest(supplied.strip(), expected_token):
            raise PermissionDeniedError("Invalid metrics credentials.")
        return

    if settings.metrics_allow_public or settings.app_env in {"local", "test"}:
        return

    client_host = request.client.host if request.client is not None else None
    if not _is_internal_client(client_host):
        raise PermissionDeniedError("Metrics endpoint is restricted to internal network scrapers.")


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    """Prometheus scrape endpoint (protected by settings/network)."""
    settings: Settings = request.app.state.settings
    _authorize_metrics_request(request, settings)
    payload = render_metrics(settings=settings)
    return Response(content=payload, media_type=CONTENT_TYPE_LATEST)
