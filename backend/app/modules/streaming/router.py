"""Authorised streaming HTTP endpoints (no audio bytes pass through FastAPI)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import DbSession, StreamSignerDep
from app.modules.auth.deps import get_current_user
from app.modules.streaming.schemas import StreamAuthorizationRead, StreamQualityOption
from app.modules.streaming.service import StreamingService
from app.modules.users.models import User

router = APIRouter(prefix="/songs", tags=["streaming"])
_CURRENT_USER = Depends(get_current_user)


@router.get("/{song_id}/stream", response_model=StreamAuthorizationRead)
def authorize_song_stream(
    song_id: UUID,
    response: Response,
    db: DbSession,
    signer: StreamSignerDep,
    request: Request,
    quality: Annotated[StreamQualityOption, Query()] = StreamQualityOption.AUTO,
    user: User = _CURRENT_USER,
) -> StreamAuthorizationRead:
    """Authenticated users (`listener|artist|admin`). Issues short-lived signed HLS URL."""
    response.headers["Cache-Control"] = "private, no-store"
    return StreamingService(db, signer, request.app.state.settings).authorize(
        user, song_id, quality=quality
    )
