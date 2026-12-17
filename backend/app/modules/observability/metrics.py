"""Prometheus metric definitions with strictly bounded label sets."""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

METRICS_REGISTRY = CollectorRegistry(auto_describe=True)

ALLOWED_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
ALLOWED_STATUS_CLASSES = frozenset({"1xx", "2xx", "3xx", "4xx", "5xx"})
ALLOWED_UPLOAD_OUTCOMES = frozenset({"init", "complete", "rejected"})
ALLOWED_PROCESSING_OUTCOMES = frozenset({"ready", "failed", "retried"})
ALLOWED_PROCESSING_STAGES = frozenset({"probe", "transcode", "package", "upload"})
ALLOWED_CELERY_QUEUES = frozenset({"default", "transcode"})
ALLOWED_PLAYBACK_OUTCOMES = frozenset({"accepted", "duplicate", "rejected"})
ALLOWED_STREAM_OUTCOMES = frozenset({"authorized", "not_found", "not_ready", "quality_not_allowed"})

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests handled by route template and status class.",
    labelnames=("method", "route", "status_class"),
    registry=METRICS_REGISTRY,
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds by method and route template.",
    labelnames=("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=METRICS_REGISTRY,
)

UPLOADS_TOTAL = Counter(
    "uploads_total",
    "Upload lifecycle outcomes (init, complete, rejected).",
    labelnames=("outcome",),
    registry=METRICS_REGISTRY,
)

PROCESSING_JOBS_TOTAL = Counter(
    "processing_jobs_total",
    "Audio processing job outcomes (ready, failed, retried).",
    labelnames=("outcome",),
    registry=METRICS_REGISTRY,
)

PROCESSING_DURATION_SECONDS = Histogram(
    "processing_duration_seconds",
    "Audio processing stage duration in seconds.",
    labelnames=("stage",),
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0),
    registry=METRICS_REGISTRY,
)

CELERY_QUEUE_DEPTH = Gauge(
    "celery_queue_depth",
    "Number of pending tasks waiting in Celery Redis queues.",
    labelnames=("queue",),
    registry=METRICS_REGISTRY,
)

PLAYBACK_EVENTS_INGESTED_TOTAL = Counter(
    "playback_events_ingested_total",
    "Playback event ingestion outcomes (accepted, duplicate, rejected).",
    labelnames=("outcome",),
    registry=METRICS_REGISTRY,
)

STREAM_AUTHORIZATIONS_TOTAL = Counter(
    "stream_authorizations_total",
    "Stream authorization outcomes.",
    labelnames=("outcome",),
    registry=METRICS_REGISTRY,
)
