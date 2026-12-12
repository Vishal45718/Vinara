"""Celery queue definitions and task routing."""

from __future__ import annotations

from kombu import Queue

QUEUE_DEFAULT = "default"
QUEUE_TRANSCODE = "transcode"

SYSTEM_PING_TASK_NAME = "system.ping"
PROCESS_UPLOAD_TASK_NAME = "uploads.process_upload"

TASK_QUEUES: tuple[Queue, ...] = (
    Queue(QUEUE_DEFAULT),
    Queue(QUEUE_TRANSCODE),
)

TASK_ROUTES: dict[str, dict[str, str]] = {
    SYSTEM_PING_TASK_NAME: {"queue": QUEUE_DEFAULT},
    PROCESS_UPLOAD_TASK_NAME: {"queue": QUEUE_TRANSCODE},
}
