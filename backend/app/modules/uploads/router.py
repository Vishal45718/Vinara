"""Direct-to-storage audio upload endpoints (no audio bytes pass through FastAPI)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import DbSession, ObjectStorageDep, ProcessingQueueDep
from app.api.rate_limits import user_rate_limit
from app.core.ratelimit import enforce_upload_quota
from app.db.enums import UserRole
from app.modules.auth.deps import require_role
from app.modules.uploads.schemas import (
    UploadCompleteRequest,
    UploadCompleteResponse,
    UploadInitRequest,
    UploadInitResponse,
    UploadRetryResponse,
)
from app.modules.uploads.service import UploadService
from app.modules.users.models import User

router = APIRouter(prefix="/songs", tags=["uploads"])
_ARTIST = Depends(require_role(UserRole.ARTIST))
_ARTIST_OR_ADMIN = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.post(
    "/upload-init",
    response_model=UploadInitResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(user_rate_limit("write"))],
)
def init_song_upload(
    body: UploadInitRequest,
    db: DbSession,
    storage: ObjectStorageDep,
    request: Request,
    user: User = _ARTIST,
) -> UploadInitResponse:
    """Role artist. Creates a draft song/asset and returns a presigned S3 PUT URL."""
    enforce_upload_quota(request, str(user.id), body.size_bytes)
    return UploadService(db, storage, request.app.state.settings).init_upload(user.id, body)


@router.post(
    "/{song_id}/upload-complete",
    response_model=UploadCompleteResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(user_rate_limit("write"))],
)
def complete_song_upload(
    song_id: UUID,
    body: UploadCompleteRequest,
    db: DbSession,
    storage: ObjectStorageDep,
    queue: ProcessingQueueDep,
    request: Request,
    user: User = _ARTIST,
) -> UploadCompleteResponse:
    """Role artist (owner only). Verifies uploaded object and enqueues async processing."""
    return UploadService(db, storage, request.app.state.settings, queue).complete_upload(
        song_id, user.id, body
    )


@router.post(
    "/{song_id}/retry",
    response_model=UploadRetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(user_rate_limit("write"))],
)
def retry_failed_song_upload(
    song_id: UUID,
    db: DbSession,
    storage: ObjectStorageDep,
    queue: ProcessingQueueDep,
    request: Request,
    user: User = _ARTIST_OR_ADMIN,
) -> UploadRetryResponse:
    """Role artist (owner) or admin. Re-queues a FAILED song's latest upload for processing."""
    return UploadService(db, storage, request.app.state.settings, queue).retry_failed_upload(
        song_id, user.id, user.role
    )
