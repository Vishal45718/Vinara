"""Direct-to-storage audio upload endpoints (no audio bytes pass through FastAPI)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import DbSession, ObjectStorageDep
from app.db.enums import UserRole
from app.modules.auth.deps import require_role
from app.modules.uploads.schemas import UploadInitRequest, UploadInitResponse
from app.modules.uploads.service import UploadService
from app.modules.users.models import User

router = APIRouter(prefix="/songs", tags=["uploads"])
_ARTIST = Depends(require_role(UserRole.ARTIST))


@router.post("/upload-init", response_model=UploadInitResponse, status_code=status.HTTP_201_CREATED)
def init_song_upload(
    body: UploadInitRequest,
    db: DbSession,
    storage: ObjectStorageDep,
    request: Request,
    user: User = _ARTIST,
) -> UploadInitResponse:
    """Role artist. Creates a draft song/asset and returns a presigned S3 PUT URL."""
    return UploadService(db, storage, request.app.state.settings).init_upload(user.id, body)
