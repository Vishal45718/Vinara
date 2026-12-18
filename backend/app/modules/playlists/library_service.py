"""Service layer for user liked songs."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.common.pagination import decode_cursor, encode_cursor
from app.core.errors import NotFoundError
from app.db.enums import SongStatus
from app.modules.artists.service import ArtistService
from app.modules.catalogue.service import CatalogueService
from app.modules.playlists.library_repository import LibraryRepository
from app.modules.playlists.library_schemas import (
    FollowedArtistItemRead,
    FollowedArtistsPage,
    LikedSongItemRead,
    LikedSongsPage,
)


class LibraryService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = LibraryRepository(db)

    def like_song(self, user_id: uuid.UUID, song_id: uuid.UUID) -> None:
        song = CatalogueService(self._db).get_active_song_or_raise(song_id)
        if song.status is not SongStatus.READY:
            raise NotFoundError("Song not found.", code="song_not_found")
        self._repo.add_like(user_id, song_id)
        self._db.commit()

    def unlike_song(self, user_id: uuid.UUID, song_id: uuid.UUID) -> None:
        self._repo.remove_like(user_id, song_id)
        self._db.commit()

    def get_liked_song_ids(
        self, user_id: uuid.UUID | None, song_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        if user_id is None or not song_ids:
            return set()
        return self._repo.get_liked_song_ids(user_id, song_ids)

    def list_liked_songs(
        self,
        user_id: uuid.UUID,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> LikedSongsPage:
        cursor_created_at: datetime | None = None
        cursor_song_id: uuid.UUID | None = None
        if cursor is not None:
            payload = decode_cursor(cursor)
            cursor_created_at = datetime.fromisoformat(str(payload["created_at"]))
            cursor_song_id = uuid.UUID(str(payload["song_id"]))

        rows = self._repo.list_liked_songs(
            user_id,
            limit=limit + 1,
            cursor_created_at=cursor_created_at,
            cursor_song_id=cursor_song_id,
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = (
            encode_cursor(
                {
                    "created_at": page_rows[-1].created_at.isoformat(),
                    "song_id": str(page_rows[-1].song_id),
                }
            )
            if has_more and page_rows
            else None
        )
        items = [
            LikedSongItemRead(song_id=row.song_id, liked_at=row.created_at, liked=True)
            for row in page_rows
        ]
        return LikedSongsPage(items=items, next_cursor=next_cursor)

    def follow_artist(self, user_id: uuid.UUID, artist_id: uuid.UUID) -> None:
        ArtistService(self._db).get_public_profile(artist_id)
        self._repo.add_follow(user_id, artist_id)
        self._db.commit()

    def unfollow_artist(self, user_id: uuid.UUID, artist_id: uuid.UUID) -> None:
        self._repo.remove_follow(user_id, artist_id)
        self._db.commit()

    def get_followed_artist_ids(
        self, user_id: uuid.UUID | None, artist_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        if user_id is None or not artist_ids:
            return set()
        return self._repo.get_followed_artist_ids(user_id, artist_ids)

    def count_artist_followers(self, artist_id: uuid.UUID) -> int:
        return self._repo.count_artist_followers(artist_id)

    def list_followed_artists(
        self,
        user_id: uuid.UUID,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> FollowedArtistsPage:
        cursor_created_at: datetime | None = None
        cursor_artist_id: uuid.UUID | None = None
        if cursor is not None:
            payload = decode_cursor(cursor)
            cursor_created_at = datetime.fromisoformat(str(payload["created_at"]))
            cursor_artist_id = uuid.UUID(str(payload["artist_id"]))

        rows = self._repo.list_followed_artists(
            user_id,
            limit=limit + 1,
            cursor_created_at=cursor_created_at,
            cursor_artist_id=cursor_artist_id,
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = (
            encode_cursor(
                {
                    "created_at": page_rows[-1].created_at.isoformat(),
                    "artist_id": str(page_rows[-1].artist_id),
                }
            )
            if has_more and page_rows
            else None
        )
        items = [
            FollowedArtistItemRead(
                artist_id=row.artist_id, followed_at=row.created_at, is_followed=True
            )
            for row in page_rows
        ]
        return FollowedArtistsPage(items=items, next_cursor=next_cursor)
