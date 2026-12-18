"""Playlist CRUD endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.common.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.modules.auth.deps import get_current_user, get_optional_current_user
from app.modules.playlists.schemas import (
    PlaylistCreate,
    PlaylistDetailRead,
    PlaylistRead,
    PlaylistReplace,
    PlaylistSongAdd,
    PlaylistSongMove,
    PlaylistSongRead,
)
from app.modules.playlists.service import PlaylistService
from app.modules.users.models import User

router = APIRouter(prefix="/playlists", tags=["playlists"])
_OPTIONAL_USER = Depends(get_optional_current_user)


@router.post(
    "",
    response_model=PlaylistRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(user_rate_limit("write"))],
)
def create_playlist(
    body: PlaylistCreate,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> PlaylistRead:
    """Authenticated. Creates a playlist owned by the caller."""
    return PlaylistService(db).create(user.id, body)


@router.get("", response_model=CursorPage[PlaylistRead])
def list_my_playlists(
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> CursorPage[PlaylistRead]:
    """Authenticated. Lists only the caller's playlists, newest updated first."""
    return PlaylistService(db).list_owned(user.id, limit=limit, cursor=cursor)


@router.get("/{playlist_id}", response_model=PlaylistDetailRead)
def get_playlist(
    playlist_id: UUID,
    db: DbSession,
    user: User | None = _OPTIONAL_USER,
) -> PlaylistDetailRead:
    """Visible to anyone for public/unlisted playlists; private playlists are owner-only."""
    return PlaylistService(db).get(playlist_id, user.id if user is not None else None)


@router.put(
    "/{playlist_id}",
    response_model=PlaylistRead,
    dependencies=[Depends(user_rate_limit("write"))],
)
def replace_playlist(
    playlist_id: UUID,
    body: PlaylistReplace,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> PlaylistRead:
    """Authenticated owner only. Replaces name, description, and visibility."""
    return PlaylistService(db).replace(playlist_id, user.id, body)


@router.delete(
    "/{playlist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(user_rate_limit("write"))],
)
def delete_playlist(
    playlist_id: UUID,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> Response:
    """Authenticated owner only. Cascades dependent playlist-song rows."""
    PlaylistService(db).delete(playlist_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{playlist_id}/songs",
    response_model=PlaylistSongRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(user_rate_limit("write"))],
)
def add_song_to_playlist(
    playlist_id: UUID,
    body: PlaylistSongAdd,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> PlaylistSongRead:
    """Authenticated owner only. Adds an active READY song at the requested zero-based position."""
    return PlaylistService(db).add_song(playlist_id, user.id, body)


@router.delete(
    "/{playlist_id}/songs/{song_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(user_rate_limit("write"))],
)
def remove_song_from_playlist(
    playlist_id: UUID,
    song_id: UUID,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> Response:
    """Authenticated owner only. Removes a song and closes the resulting position gap."""
    PlaylistService(db).remove_song(playlist_id, song_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{playlist_id}/songs/{song_id}",
    response_model=PlaylistSongRead,
    dependencies=[Depends(user_rate_limit("write"))],
)
def move_song_in_playlist(
    playlist_id: UUID,
    song_id: UUID,
    body: PlaylistSongMove,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> PlaylistSongRead:
    """Authenticated owner only. Moves a song to a zero-based position in the current order."""
    return PlaylistService(db).move_song(playlist_id, song_id, user.id, body)
