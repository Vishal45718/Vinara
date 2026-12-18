"""HTTP endpoints for user liked songs."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.modules.auth.deps import get_current_user
from app.modules.playlists.library_schemas import FollowedArtistsPage, LikedSongsPage
from app.modules.playlists.library_service import LibraryService
from app.modules.users.models import User

songs_like_router = APIRouter(prefix="/songs", tags=["library"])
artists_follow_router = APIRouter(prefix="/artists", tags=["library"])
users_library_router = APIRouter(prefix="/users/me", tags=["library"])


@songs_like_router.post(
    "/{song_id}/like",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(user_rate_limit("write"))],
)
def like_song(
    song_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> Response:
    LibraryService(db).like_song(current_user.id, song_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@songs_like_router.delete(
    "/{song_id}/like",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(user_rate_limit("write"))],
)
def unlike_song(
    song_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> Response:
    LibraryService(db).unlike_song(current_user.id, song_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@users_library_router.get("/liked-songs", response_model=LikedSongsPage)
def list_liked_songs(
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> LikedSongsPage:
    return LibraryService(db).list_liked_songs(current_user.id, cursor=cursor, limit=limit)


@artists_follow_router.post(
    "/{artist_id}/follow",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(user_rate_limit("write"))],
)
def follow_artist(
    artist_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> Response:
    LibraryService(db).follow_artist(current_user.id, artist_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@artists_follow_router.delete(
    "/{artist_id}/follow",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(user_rate_limit("write"))],
)
def unfollow_artist(
    artist_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
) -> Response:
    LibraryService(db).unfollow_artist(current_user.id, artist_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@users_library_router.get("/following", response_model=FollowedArtistsPage)
def list_followed_artists(
    current_user: Annotated[User, Depends(get_current_user)],
    db: DbSession,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> FollowedArtistsPage:
    return LibraryService(db).list_followed_artists(current_user.id, cursor=cursor, limit=limit)
