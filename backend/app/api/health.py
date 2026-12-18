"""Liveness and readiness endpoints (root level, not versioned; see 06-api-contract.md)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import lru_cache
from time import monotonic

import redis
from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text

from app.api.deps import get_object_storage
from app.core.config import Settings
from app.platform.storage.base import ObjectStorage
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)
router = APIRouter(tags=["observability"])


class HealthResponse(BaseModel):
    status: str
    version: str


class ReadyResponse(BaseModel):
    status: str
    checks: dict[str, str]


ReadinessCheck = Callable[[Request], None]


@lru_cache(maxsize=8)
def _database_probe_engine(database_url: str, timeout_seconds: float) -> Engine:
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        pool_timeout=timeout_seconds,
        connect_args={"connect_timeout": max(1, int(timeout_seconds))},
    )


def check_database(request: Request) -> None:
    settings: Settings = request.app.state.settings
    timeout_ms = int(settings.healthcheck_timeout_seconds * 1000)
    with _database_probe_engine(
        settings.database_url, settings.healthcheck_timeout_seconds
    ).begin() as conn:
        conn.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
        conn.execute(text("SELECT 1"))


def check_redis(request: Request) -> None:
    settings: Settings = request.app.state.settings
    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=settings.healthcheck_timeout_seconds,
        socket_timeout=settings.healthcheck_timeout_seconds,
    )
    try:
        client.ping()
    finally:
        client.close()


def check_storage(request: Request) -> None:
    settings: Settings = request.app.state.settings
    storage: ObjectStorage = get_object_storage(request)
    storage.check_bucket(bucket=settings.s3_bucket_originals)
    storage.check_bucket(bucket=settings.s3_bucket_media)


def check_worker(request: Request) -> None:
    settings: Settings = request.app.state.settings
    timeout = settings.healthcheck_timeout_seconds
    started = monotonic()
    with celery_app.connection_for_read(connect_timeout=timeout) as connection:
        connection.ensure_connection(max_retries=0, timeout=timeout)
        remaining = timeout - (monotonic() - started)
        if remaining <= 0:
            raise TimeoutError("Celery broker connection timed out.")
        replies = celery_app.control.ping(timeout=remaining, connection=connection)
    if not replies:
        raise TimeoutError("No Celery worker replied to the readiness ping.")


# Keep probes replaceable so tests and future dependencies can register independent checks.
READINESS_CHECKS: dict[str, ReadinessCheck] = {
    "database": check_database,
    "redis": check_redis,
    "storage": check_storage,
    "worker": check_worker,
}


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health(request: Request, response: Response) -> HealthResponse:
    """Process is up. Never touches dependencies, so it cannot cascade failures."""
    response.headers["Cache-Control"] = "no-store"
    settings: Settings = request.app.state.settings
    return HealthResponse(status="ok", version=settings.app_version)


@router.get(
    "/ready",
    response_model=ReadyResponse,
    summary="Readiness probe",
    responses={503: {"model": ReadyResponse}},
)
def ready(request: Request, response: Response) -> ReadyResponse:
    """Dependencies are reachable. Returns 503 when any check fails."""
    results: dict[str, str] = {}
    for name, check in READINESS_CHECKS.items():
        try:
            check(request)
            results[name] = "ok"
        except Exception:
            logger.warning("readiness check failed: %s", name)
            results[name] = "fail"
    response.headers["Cache-Control"] = "no-store"
    healthy = all(v == "ok" for v in results.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if healthy else "degraded", checks=results)
