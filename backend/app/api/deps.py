"""Shared FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.streaming.signer import HmacEdgeStreamSigner, StreamSigner
from app.modules.uploads.queue import CeleryProcessingQueue, ProcessingQueue
from app.platform.storage.base import ObjectStorage
from app.platform.storage.s3 import S3ObjectStorage

DbSession = Annotated[Session, Depends(get_db)]


def get_object_storage(request: Request) -> ObjectStorage:
    storage: ObjectStorage | None = getattr(request.app.state, "object_storage", None)
    if storage is None:
        storage = S3ObjectStorage.from_settings(request.app.state.settings)
        request.app.state.object_storage = storage
    return storage


def get_processing_queue(request: Request) -> ProcessingQueue:
    queue: ProcessingQueue | None = getattr(request.app.state, "processing_queue", None)
    if queue is None:
        queue = CeleryProcessingQueue()
        request.app.state.processing_queue = queue
    return queue


def get_stream_signer(request: Request) -> StreamSigner:
    signer: StreamSigner | None = getattr(request.app.state, "stream_signer", None)
    if signer is None:
        signer = HmacEdgeStreamSigner.from_settings(request.app.state.settings)
        request.app.state.stream_signer = signer
    return signer


ObjectStorageDep = Annotated[ObjectStorage, Depends(get_object_storage)]
ProcessingQueueDep = Annotated[ProcessingQueue, Depends(get_processing_queue)]
StreamSignerDep = Annotated[StreamSigner, Depends(get_stream_signer)]
