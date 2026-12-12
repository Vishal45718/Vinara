"""Artist-owned song metadata endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import DbSession
from app.db.enums import UserRole
from app.modules.auth.deps import require_role
from app.modules.catalogue.schemas import SongCreditRead, SongMetadataRead, SongUpdate
from app.modules.catalogue.service import CatalogueService
from app.modules.users.models import User

router = APIRouter(prefix="/songs", tags=["songs"])
_ARTIST = Depends(require_role(UserRole.ARTIST))
_ARTIST_OR_ADMIN = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.patch("/{song_id}", response_model=SongMetadataRead)
def update_song_metadata(
    song_id: UUID,
    body: SongUpdate,
    db: DbSession,
    user: User = _ARTIST,
) -> SongMetadataRead:
    service = CatalogueService(db)
    song = service.update_song(song_id, user.id, body)
    response = SongMetadataRead.model_validate(song)
    credits = [SongCreditRead.model_validate(credit) for credit in service.get_credits(song.id)]
    return response.model_copy(update={"artists": credits})


@router.delete("/{song_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_song_metadata(
    song_id: UUID,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> Response:
    CatalogueService(db).soft_delete_song(song_id, user.id, user.role)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
