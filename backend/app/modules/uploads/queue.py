"""Processing queue interface for async upload jobs (Celery implementation arrives in T14)."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID


class ProcessingQueue(Protocol):
    def enqueue_process_upload(self, asset_id: UUID) -> None: ...


class InMemoryProcessingQueue:
    """Fake queue recording enqueued asset IDs for tests and pre-worker local dev."""

    def __init__(self) -> None:
        self.enqueued_asset_ids: list[UUID] = []

    def enqueue_process_upload(self, asset_id: UUID) -> None:
        self.enqueued_asset_ids.append(asset_id)
