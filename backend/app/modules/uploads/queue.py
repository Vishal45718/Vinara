"""Processing queue interface and Celery/in-memory implementations."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from celery.exceptions import CeleryError
from kombu.exceptions import KombuError

from app.core.errors import QueueError
from app.core.logging import get_request_id
from app.worker.celery_app import celery_app
from app.worker.queues import PROCESS_UPLOAD_TASK_NAME, QUEUE_TRANSCODE


class ProcessingQueue(Protocol):
    def enqueue_process_upload(self, asset_id: UUID) -> None: ...


class InMemoryProcessingQueue:
    """Fake queue recording enqueued asset IDs for unit and API tests."""

    def __init__(self) -> None:
        self.enqueued_asset_ids: list[UUID] = []

    def enqueue_process_upload(self, asset_id: UUID) -> None:
        self.enqueued_asset_ids.append(asset_id)


class CeleryProcessingQueue:
    """Production queue dispatching upload processing tasks to Celery."""

    def enqueue_process_upload(self, asset_id: UUID) -> None:
        request_id = get_request_id()
        try:
            if request_id is not None:
                celery_app.send_task(
                    PROCESS_UPLOAD_TASK_NAME,
                    args=[str(asset_id)],
                    queue=QUEUE_TRANSCODE,
                    headers={"x-request-id": request_id},
                )
            else:
                celery_app.send_task(
                    PROCESS_UPLOAD_TASK_NAME,
                    args=[str(asset_id)],
                    queue=QUEUE_TRANSCODE,
                )
        except (KombuError, CeleryError, OSError) as exc:
            raise QueueError("Failed to enqueue background processing job.") from exc
