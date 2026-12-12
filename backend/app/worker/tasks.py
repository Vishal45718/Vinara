"""Celery task definitions for upload processing and abandoned upload cleanup."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded

from app.core.config import get_settings
from app.core.errors import StorageError
from app.modules.uploads.cleanup import cleanup_abandoned_uploads
from app.modules.uploads.processing import process_uploaded_asset
from app.modules.uploads.publish import mark_asset_processing_failed
from app.platform.storage.s3 import S3ObjectStorage
from app.worker.celery_app import (
    DEFAULT_SOFT_TIME_LIMIT_SECONDS,
    DEFAULT_TIME_LIMIT_SECONDS,
    SonaraTask,
    celery_app,
    task_session,
)
from app.worker.queues import (
    CLEANUP_ABANDONED_UPLOADS_TASK_NAME,
    PROCESS_UPLOAD_TASK_NAME,
    QUEUE_DEFAULT,
    QUEUE_TRANSCODE,
    SYSTEM_PING_TASK_NAME,
)

logger = logging.getLogger(__name__)


def _safe_task_failure_reason(exc: Exception) -> str:
    if isinstance(exc, SoftTimeLimitExceeded):
        return "Audio processing exceeded the allowed time limit. Please retry."
    if isinstance(exc, StorageError):
        return "Temporary storage error while processing audio. Please retry."
    if isinstance(exc, ConnectionError | TimeoutError):
        return "Temporary network error while processing audio. Please retry."
    return "Audio processing failed unexpectedly. Please retry."


class ProcessUploadTask(SonaraTask):
    """Upload task base marking PROCESSING songs FAILED when retries are exhausted."""

    abstract = True

    def on_failure(
        self,
        exc: Exception,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        einfo: Any,
    ) -> None:
        super().on_failure(exc, task_id, args, kwargs, einfo)
        raw_asset_id = args[0] if args else kwargs.get("asset_id")
        if not isinstance(raw_asset_id, str):
            return
        try:
            parsed_asset_id = UUID(raw_asset_id)
        except ValueError:
            return
        reason = _safe_task_failure_reason(exc)
        try:
            with task_session() as session:
                mark_asset_processing_failed(session, asset_id=parsed_asset_id, reason=reason)
        except Exception:
            logger.exception(
                "process_upload.on_failure status update failed asset_id=%s",
                parsed_asset_id,
            )


@celery_app.task(name=SYSTEM_PING_TASK_NAME, base=SonaraTask, queue=QUEUE_DEFAULT)
def ping() -> str:
    return "pong"


@celery_app.task(
    name=PROCESS_UPLOAD_TASK_NAME,
    base=ProcessUploadTask,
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
    """Download, probe, transcode to AAC HLS, upload renditions, and publish."""
    parsed_asset_id = UUID(asset_id)
    storage = S3ObjectStorage.from_settings(get_settings())
    with task_session() as session:
        return process_uploaded_asset(session, storage, parsed_asset_id)


@celery_app.task(
    name=CLEANUP_ABANDONED_UPLOADS_TASK_NAME,
    base=SonaraTask,
    queue=QUEUE_DEFAULT,
    autoretry_for=(ConnectionError, TimeoutError, StorageError),
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=3,
)
def cleanup_abandoned_uploads_task() -> dict[str, int]:
    """Delete expired PENDING_UPLOAD sessions (> 24 h) and orphaned storage objects."""
    settings = get_settings()
    storage = S3ObjectStorage.from_settings(settings)
    with task_session() as session:
        result = cleanup_abandoned_uploads(
            session, storage, max_age_hours=settings.abandoned_upload_ttl_hours
        )
    return {
        "inspected_assets": result.inspected_assets,
        "deleted_assets": result.deleted_assets,
        "deleted_songs": result.deleted_songs,
        "deleted_objects": result.deleted_objects,
    }
