"""Liveness and readiness endpoints (root level, not versioned; see 06-api-contract.md)."""

from __future__ import annotations

import logging
from collections.abc import Callable

import redis
from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_engine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["observability"])


class HealthResponse(BaseModel):
    status: str
    version: str


class ReadyResponse(BaseModel):
    status: str
    checks: dict[str, str]


def check_database() -> None:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


def check_redis() -> None:
    settings = get_settings()
    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=settings.healthcheck_timeout_seconds,
        socket_timeout=settings.healthcheck_timeout_seconds,
    )
    try:
        client.ping()
    finally:
        client.close()  # type: ignore[no-untyped-call]


# Registry so later tasks can add checks (object storage in T42) without editing the endpoint.
READINESS_CHECKS: dict[str, Callable[[], None]] = {
    "database": check_database,
    "redis": check_redis,
}


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health() -> HealthResponse:
    """Process is up. Never touches dependencies, so it cannot cascade failures."""
    return HealthResponse(status="ok", version=get_settings().app_version)


@router.get(
    "/ready",
    response_model=ReadyResponse,
    summary="Readiness probe",
    responses={503: {"model": ReadyResponse}},
)
def ready(response: Response) -> ReadyResponse:
    """Dependencies are reachable. Returns 503 when any check fails."""
    results: dict[str, str] = {}
    for name, check in READINESS_CHECKS.items():
        try:
            check()
            results[name] = "ok"
        except Exception:
            logger.warning("readiness check failed: %s", name, exc_info=True)
            results[name] = "fail"
    healthy = all(v == "ok" for v in results.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if healthy else "degraded", checks=results)
