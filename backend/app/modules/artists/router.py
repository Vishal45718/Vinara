"""Artist profile endpoints.

`/artists/me` routes are declared before `/artists/{artist_id}` so static path segments
always resolve unambiguously.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.common.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.db.enums import UserRole
from app.modules.artists.schemas import (
    AlbumCreate,
    AlbumOwnerRead,
    AlbumUpdate,
    ArtistCreate,
    ArtistOwnerRead,
    ArtistPublicRead,
    ArtistUpdate,
)
from app.modules.artists.service import ArtistService
from app.modules.auth.deps import get_current_user, require_role
from app.modules.users.models import User

router = APIRouter(prefix="/artists", tags=["artists"])
albums_router = APIRouter(prefix="/albums", tags=["albums"])
_CURRENT_USER = Depends(get_current_user)
_ARTIST_OR_ADMIN = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.post(
    "/me",
    response_model=ArtistOwnerRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(user_rate_limit("write"))],
)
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


@router.patch(
    "/me", response_model=ArtistOwnerRead, dependencies=[Depends(user_rate_limit("write"))]
)
def update_my_artist_profile(
    body: ArtistUpdate,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> ArtistOwnerRead:
    """Role artist or admin. Partially updates the caller's own artist profile."""
    artist = ArtistService(db).update_my_profile(user.id, body)
    return ArtistOwnerRead.model_validate(artist)


@router.get("/me/albums", response_model=CursorPage[AlbumOwnerRead])
def list_my_albums(
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> CursorPage[AlbumOwnerRead]:
    """Role artist or admin. Returns cursor-paginated albums owned by the caller's artist."""
    return ArtistService(db).list_my_albums(user.id, limit=limit, cursor=cursor)


@router.get("/{artist_id}", response_model=ArtistPublicRead)
def get_artist_profile(artist_id: UUID, db: DbSession) -> ArtistPublicRead:
    """Public. Returns an artist's public profile without private owner or storage-key fields."""
    artist = ArtistService(db).get_public_profile(artist_id)
    return ArtistPublicRead.model_validate(artist)


@albums_router.post(
    "",
    response_model=AlbumOwnerRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(user_rate_limit("write"))],
)
def create_album(
    body: AlbumCreate,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> AlbumOwnerRead:
    album = ArtistService(db).create_album(user.id, body)
    return AlbumOwnerRead.model_validate(album)


@albums_router.patch(
    "/{album_id}",
    response_model=AlbumOwnerRead,
    dependencies=[Depends(user_rate_limit("write"))],
)
def update_album(
    album_id: UUID,
    body: AlbumUpdate,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> AlbumOwnerRead:
    album = ArtistService(db).update_album(album_id, user.id, body)
    return AlbumOwnerRead.model_validate(album)


@albums_router.delete(
    "/{album_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(user_rate_limit("write"))],
)
def delete_album(
    album_id: UUID,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> Response:
    ArtistService(db).delete_album(album_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
