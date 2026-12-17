"""Playlist CRUD endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import DbSession
from app.common.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.modules.auth.deps import get_current_user, get_optional_current_user
from app.modules.playlists.schemas import (
    PlaylistCreate,
    PlaylistDetailRead,
    PlaylistRead,
    PlaylistReplace,
)
from app.modules.playlists.service import PlaylistService
from app.modules.users.models import User

router = APIRouter(prefix="/playlists", tags=["playlists"])
_OPTIONAL_USER = Depends(get_optional_current_user)


@router.post("", response_model=PlaylistRead, status_code=status.HTTP_201_CREATED)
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


@router.put("/{playlist_id}", response_model=PlaylistRead)
def replace_playlist(
    playlist_id: UUID,
    body: PlaylistReplace,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> PlaylistRead:
    """Authenticated owner only. Replaces name, description, and visibility."""
    return PlaylistService(db).replace(playlist_id, user.id, body)


@router.delete("/{playlist_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_playlist(
    playlist_id: UUID,
    db: DbSession,
    user: Annotated[User, Depends(get_current_user)],
) -> Response:
    """Authenticated owner only. Cascades dependent playlist-song rows."""
    PlaylistService(db).delete(playlist_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
