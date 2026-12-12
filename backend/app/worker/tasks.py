"""Celery task definitions. Audio probe/transcode pipelines arrive in T15-T17."""

from __future__ import annotations

import logging
from uuid import UUID

from app.core.config import get_settings
from app.core.errors import StorageError
from app.modules.uploads.processing import process_uploaded_asset
from app.platform.storage.s3 import S3ObjectStorage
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
    """Download uploaded original, run ffprobe validation, and persist asset/song state."""
    parsed_asset_id = UUID(asset_id)
    storage = S3ObjectStorage.from_settings(get_settings())
    with task_session() as session:
        return process_uploaded_asset(session, storage, parsed_asset_id)
