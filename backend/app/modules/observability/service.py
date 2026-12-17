"""Public observability service interface for recording and exporting metrics."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

import redis
from prometheus_client import generate_latest

from app.core.config import Settings, get_settings
from app.modules.observability.metrics import (
    ALLOWED_CELERY_QUEUES,
    ALLOWED_HTTP_METHODS,
    ALLOWED_PLAYBACK_OUTCOMES,
    ALLOWED_PROCESSING_OUTCOMES,
    ALLOWED_PROCESSING_STAGES,
    ALLOWED_STATUS_CLASSES,
    ALLOWED_STREAM_OUTCOMES,
    ALLOWED_UPLOAD_OUTCOMES,
    CELERY_QUEUE_DEPTH,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    METRICS_REGISTRY,
    PLAYBACK_EVENTS_INGESTED_TOTAL,
    PROCESSING_DURATION_SECONDS,
    PROCESSING_JOBS_TOTAL,
    STREAM_AUTHORIZATIONS_TOTAL,
    UPLOADS_TOTAL,
)

logger = logging.getLogger(__name__)


def normalize_http_method(method: str) -> str:
    upper = method.strip().upper()
    return upper if upper in ALLOWED_HTTP_METHODS else "OTHER"


def status_class_for_code(status_code: int) -> str:
    bucket = f"{status_code // 100}xx"
    return bucket if bucket in ALLOWED_STATUS_CLASSES else "5xx"


def record_http_request(
    *,
    method: str,
    route: str,
    status_code: int,
    duration_seconds: float,
) -> None:
    safe_method = normalize_http_method(method)
    safe_route = route or "unmatched"
    safe_status_class = status_class_for_code(status_code)
    HTTP_REQUESTS_TOTAL.labels(
        method=safe_method,
        route=safe_route,
        status_class=safe_status_class,
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=safe_method,
        route=safe_route,
    ).observe(max(0.0, duration_seconds))


def record_upload(outcome: str) -> None:
    if outcome not in ALLOWED_UPLOAD_OUTCOMES:
        raise ValueError(f"Unsupported upload metric outcome: {outcome}")
    UPLOADS_TOTAL.labels(outcome=outcome).inc()


def record_processing_job(outcome: str) -> None:
    if outcome not in ALLOWED_PROCESSING_OUTCOMES:
        raise ValueError(f"Unsupported processing job outcome: {outcome}")
    PROCESSING_JOBS_TOTAL.labels(outcome=outcome).inc()


def observe_processing_stage(stage: str, duration_seconds: float) -> None:
    if stage not in ALLOWED_PROCESSING_STAGES:
        raise ValueError(f"Unsupported processing stage: {stage}")
    PROCESSING_DURATION_SECONDS.labels(stage=stage).observe(max(0.0, duration_seconds))


@contextmanager
def time_processing_stage(stage: str) -> Iterator[None]:
    if stage not in ALLOWED_PROCESSING_STAGES:
        raise ValueError(f"Unsupported processing stage: {stage}")
    started = time.perf_counter()
    try:
        yield
    finally:
        observe_processing_stage(stage, time.perf_counter() - started)


def set_celery_queue_depth(queue: str, depth: int) -> None:
    if queue not in ALLOWED_CELERY_QUEUES:
        raise ValueError(f"Unsupported Celery queue metric label: {queue}")
    CELERY_QUEUE_DEPTH.labels(queue=queue).set(max(0, depth))


def refresh_celery_queue_depths(settings: Settings | None = None) -> None:
    """Sample Redis LLEN for bounded Celery queues without failing /metrics on broker error."""
    effective_settings = settings or get_settings()
    client = redis.Redis.from_url(
        effective_settings.celery_broker_url,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
    )
    try:
        for queue in sorted(ALLOWED_CELERY_QUEUES):
            depth = int(client.llen(queue))
            set_celery_queue_depth(queue, depth)
    except redis.RedisError:
        logger.warning("metrics.celery_queue_depth_unavailable", exc_info=True)
    finally:
        client.close()


def record_playback_events(*, accepted: int = 0, duplicates: int = 0, rejected: int = 0) -> None:
    counts = {"accepted": accepted, "duplicate": duplicates, "rejected": rejected}
    for outcome, count in counts.items():
        if outcome not in ALLOWED_PLAYBACK_OUTCOMES:
            continue
        if count > 0:
            PLAYBACK_EVENTS_INGESTED_TOTAL.labels(outcome=outcome).inc(count)


def record_stream_authorization(outcome: str) -> None:
    if outcome not in ALLOWED_STREAM_OUTCOMES:
        raise ValueError(f"Unsupported stream authorization outcome: {outcome}")
    STREAM_AUTHORIZATIONS_TOTAL.labels(outcome=outcome).inc()


def render_metrics(*, settings: Settings | None = None) -> bytes:
    """Refresh queue depth gauges and serialize Prometheus text exposition."""
    refresh_celery_queue_depths(settings)
    return generate_latest(METRICS_REGISTRY)
