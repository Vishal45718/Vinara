"""Catalogue endpoints: public song/album/artist-song reads and owner song mutations."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.common.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.db.enums import SongStatus, UserRole
from app.modules.auth.deps import get_optional_current_user, require_role
from app.modules.catalogue.schemas import (
    AlbumPublicRead,
    ArtistDashboardSongRead,
    ArtistTopSongsResponse,
    NewReleaseAlbumRead,
    RelatedAlbumsResponse,
    SongCreditRead,
    SongMetadataRead,
    SongOwnerDetailRead,
    SongPublicRead,
    SongUpdate,
)
from app.modules.catalogue.service import CatalogueService
from app.modules.users.models import User

router = APIRouter(prefix="/songs", tags=["songs"])
artists_songs_router = APIRouter(prefix="/artists", tags=["catalogue"])
albums_router = APIRouter(prefix="/albums", tags=["albums"])
discover_router = APIRouter(prefix="/discover", tags=["discover"])

_OPTIONAL_USER = Depends(get_optional_current_user)
_ARTIST = Depends(require_role(UserRole.ARTIST))
_ARTIST_OR_ADMIN = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.get("/{song_id}", response_model=SongPublicRead | SongOwnerDetailRead)
def get_song_detail(
    song_id: UUID,
    db: DbSession,
    user: User | None = _OPTIONAL_USER,
) -> SongPublicRead | SongOwnerDetailRead:
    """Public for READY songs; non-READY songs and status fields are visible only to owner/admin."""
    return CatalogueService(db).get_song_detail(song_id, user)


@router.patch(
    "/{song_id}",
    response_model=SongMetadataRead,
    dependencies=[Depends(user_rate_limit("write"))],
)
def update_song_metadata(
    song_id: UUID,
    body: SongUpdate,
    db: DbSession,
    user: User = _ARTIST,
) -> SongMetadataRead:
    """Role artist (owner only). Partially updates song metadata and artist credits."""
    service = CatalogueService(db)
    song = service.update_song(song_id, user.id, body)
    response = SongMetadataRead.model_validate(song)
    credits = [SongCreditRead.model_validate(credit) for credit in service.get_credits(song.id)]
    return response.model_copy(update={"artists": credits})


@router.delete(
    "/{song_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(user_rate_limit("write"))],
)
def delete_song_metadata(
    song_id: UUID,
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
) -> Response:
    """Role artist (owner) or admin (takedown). Soft-deletes a song."""
    CatalogueService(db).soft_delete_song(song_id, user.id, user.role)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Declared before `/{artist_id}/songs` so `/artists/me/*` always resolves first.
@artists_songs_router.get("/me/songs", response_model=CursorPage[ArtistDashboardSongRead])
def list_my_songs(
    db: DbSession,
    user: User = _ARTIST_OR_ADMIN,
    status: Annotated[SongStatus | None, Query()] = None,
    album_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> CursorPage[ArtistDashboardSongRead]:
    """Role artist or admin. Lists the caller's own active songs across all statuses."""
    return CatalogueService(db).list_my_songs(
        user.id,
        status=status,
        album_id=album_id,
        limit=limit,
        cursor=cursor,
    )


@artists_songs_router.get("/{artist_id}/songs", response_model=CursorPage[SongPublicRead])
def list_artist_songs(
    artist_id: UUID,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> CursorPage[SongPublicRead]:
    """Public. Returns cursor-paginated active READY songs credited to `artist_id`."""
    return CatalogueService(db).list_artist_songs(artist_id, limit=limit, cursor=cursor)


@albums_router.get("/{album_id}", response_model=AlbumPublicRead)
def get_public_album(album_id: UUID, db: DbSession) -> AlbumPublicRead:
    """Public. Returns album metadata and ordered active READY tracks."""
    return CatalogueService(db).get_public_album(album_id)


@artists_songs_router.get("/{artist_id}/top-songs", response_model=ArtistTopSongsResponse)
def list_artist_top_songs(
    artist_id: UUID,
    db: DbSession,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> ArtistTopSongsResponse:
    """Public. Returns top active READY songs for `artist_id` ordered by play count."""
    response.headers["Cache-Control"] = "public, max-age=60"
    return CatalogueService(db).list_artist_top_songs(artist_id, limit=limit)


@albums_router.get("/{album_id}/related", response_model=RelatedAlbumsResponse)
def list_related_albums(
    album_id: UUID,
    db: DbSession,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> RelatedAlbumsResponse:
    """Public. Returns related albums by the same artist with at least one active READY song."""
    response.headers["Cache-Control"] = "public, max-age=60"
    return CatalogueService(db).list_related_albums(album_id, limit=limit)


@discover_router.get("/new-releases", response_model=CursorPage[NewReleaseAlbumRead])
def list_new_releases(
    db: DbSession,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> CursorPage[NewReleaseAlbumRead]:
    """Public. Returns cursor-paginated albums with at least one active READY song."""
    response.headers["Cache-Control"] = "public, max-age=60"
    return CatalogueService(db).list_new_releases(limit=limit, cursor=cursor)
