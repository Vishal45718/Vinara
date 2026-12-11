"""Celery application. Task modules are registered here as they are implemented (T14+)."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "sonara",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.worker.tasks"],
)
celery_app.conf.update(
    task_default_queue="default",
    task_acks_late=True,  # a crashed worker must not lose a transcoding job
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # long FFmpeg jobs: do not hoard tasks
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)
