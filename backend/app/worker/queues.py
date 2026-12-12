"""Celery queue definitions and task routing."""

from __future__ import annotations

from kombu.entity import Queue

QUEUE_DEFAULT = "default"
QUEUE_TRANSCODE = "transcode"

SYSTEM_PING_TASK_NAME = "system.ping"
PROCESS_UPLOAD_TASK_NAME = "uploads.process_upload"
CLEANUP_ABANDONED_UPLOADS_TASK_NAME = "uploads.cleanup_abandoned_uploads"

TASK_QUEUES: tuple[Queue, ...] = (
    Queue(QUEUE_DEFAULT),  # type: ignore[no-untyped-call]
    Queue(QUEUE_TRANSCODE),  # type: ignore[no-untyped-call]
)

TASK_ROUTES: dict[str, dict[str, str]] = {
    SYSTEM_PING_TASK_NAME: {"queue": QUEUE_DEFAULT},
    PROCESS_UPLOAD_TASK_NAME: {"queue": QUEUE_TRANSCODE},
    CLEANUP_ABANDONED_UPLOADS_TASK_NAME: {"queue": QUEUE_DEFAULT},
}
