"""Artist profile endpoints.

`/artists/me` routes are declared before `/artists/{artist_id}` so static path segments
always resolve unambiguously.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.deps import DbSession
from app.db.enums import UserRole
from app.modules.artists.schemas import (
    ArtistCreate,
    ArtistOwnerRead,
    ArtistPublicRead,
    ArtistUpdate,
)
from app.modules.artists.service import ArtistService
from app.modules.auth.deps import get_current_user, require_role
from app.modules.users.models import User

router = APIRouter(prefix="/artists", tags=["artists"])
_CURRENT_USER = Depends(get_current_user)
_ARTIST_OR_ADMIN = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.post("/me", response_model=ArtistOwnerRead, status_code=status.HTTP_201_CREATED)
def create_my_artist_profile(
    body: ArtistCreate,
    db: DbSession,
    user: User = _CURRENT_USER,
) -> ArtistOwnerRead:
    """Authenticated (any role). Creates the caller's artist profile and sets role to artist."""
    artist = ArtistService(db).create_profile(user.id, body)
    return ArtistOwnerRead.model_validate(artist)


@router.get("/me", response_model=ArtistOwnerRead)
def get_my_artist_profile(
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> ArtistOwnerRead:
    """Role artist or admin. Returns the caller's own artist profile (including private fields)."""
    artist = ArtistService(db).get_my_profile(user.id)
    return ArtistOwnerRead.model_validate(artist)


@router.patch("/me", response_model=ArtistOwnerRead)
def update_my_artist_profile(
    body: ArtistUpdate,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> ArtistOwnerRead:
    """Role artist or admin. Partially updates the caller's own artist profile."""
    artist = ArtistService(db).update_my_profile(user.id, body)
    return ArtistOwnerRead.model_validate(artist)


@router.get("/{artist_id}", response_model=ArtistPublicRead)
def get_artist_profile(artist_id: UUID, db: DbSession) -> ArtistPublicRead:
    """Public. Returns an artist's public profile without private owner or storage-key fields."""
    artist = ArtistService(db).get_public_profile(artist_id)
    return ArtistPublicRead.model_validate(artist)
