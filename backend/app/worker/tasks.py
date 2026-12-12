"""Celery task definitions. Audio probe/transcode pipelines arrive in T15-T17."""

from __future__ import annotations

import logging
from uuid import UUID

from app.core.errors import StorageError
from app.worker.celery_app import (
    DEFAULT_SOFT_TIME_LIMIT_SECONDS,
    DEFAULT_TIME_LIMIT_SECONDS,
    SonaraTask,
    celery_app,
    task_session,
)
from app.worker.queues import (
    PROCESS_UPLOAD_TASK_NAME,
    QUEUE_DEFAULT,
    QUEUE_TRANSCODE,
    SYSTEM_PING_TASK_NAME,
)

logger = logging.getLogger(__name__)


@celery_app.task(name=SYSTEM_PING_TASK_NAME, base=SonaraTask, queue=QUEUE_DEFAULT)
def ping() -> str:
    return "pong"


@celery_app.task(
    name=PROCESS_UPLOAD_TASK_NAME,
    base=SonaraTask,
    queue=QUEUE_TRANSCODE,
    autoretry_for=(ConnectionError, TimeoutError, StorageError),
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=3,
    soft_time_limit=DEFAULT_SOFT_TIME_LIMIT_SECONDS,
    time_limit=DEFAULT_TIME_LIMIT_SECONDS,
)
def process_upload(asset_id: str) -> dict[str, str]:
    """Stub upload-processing task wired end-to-end in T14 (ffprobe/FFmpeg added in T15-T17)."""
    parsed_asset_id = UUID(asset_id)
    with task_session():
        logger.info("uploads.process_upload stub executed asset_id=%s", parsed_asset_id)
    return {"asset_id": str(parsed_asset_id), "status": "stub_ok"}
