"""Repository for user liked songs."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.modules.playlists.models import FollowedArtist, LikedSong


class LibraryRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add_like(self, user_id: uuid.UUID, song_id: uuid.UUID) -> None:
        stmt = (
            pg_insert(LikedSong)
            .values(user_id=user_id, song_id=song_id)
            .on_conflict_do_nothing(index_elements=["user_id", "song_id"])
        )
        self._db.execute(stmt)

    def remove_like(self, user_id: uuid.UUID, song_id: uuid.UUID) -> None:
        self._db.execute(
            delete(LikedSong).where(
                LikedSong.user_id == user_id,
                LikedSong.song_id == song_id,
            )
        )

    def get_liked_song_ids(self, user_id: uuid.UUID, song_ids: list[uuid.UUID]) -> set[uuid.UUID]:
        if not song_ids:
            return set()
        rows = self._db.scalars(
            select(LikedSong.song_id).where(
                LikedSong.user_id == user_id,
                LikedSong.song_id.in_(song_ids),
            )
        ).all()
        return set(rows)

    def list_liked_songs(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        cursor_created_at: datetime | None = None,
        cursor_song_id: uuid.UUID | None = None,
    ) -> list[LikedSong]:
        stmt = select(LikedSong).where(LikedSong.user_id == user_id)
        if cursor_created_at is not None and cursor_song_id is not None:
            stmt = stmt.where(
                or_(
                    LikedSong.created_at < cursor_created_at,
                    and_(
                        LikedSong.created_at == cursor_created_at,
                        LikedSong.song_id < cursor_song_id,
                    ),
                )
            )
        stmt = stmt.order_by(LikedSong.created_at.desc(), LikedSong.song_id.desc()).limit(limit)
        return list(self._db.scalars(stmt).all())

    def add_follow(self, user_id: uuid.UUID, artist_id: uuid.UUID) -> None:
        stmt = (
            pg_insert(FollowedArtist)
            .values(user_id=user_id, artist_id=artist_id)
            .on_conflict_do_nothing(index_elements=["user_id", "artist_id"])
        )
        self._db.execute(stmt)

    def remove_follow(self, user_id: uuid.UUID, artist_id: uuid.UUID) -> None:
        self._db.execute(
            delete(FollowedArtist).where(
                FollowedArtist.user_id == user_id,
                FollowedArtist.artist_id == artist_id,
            )
        )

    def get_followed_artist_ids(
        self, user_id: uuid.UUID, artist_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        if not artist_ids:
            return set()
        rows = self._db.scalars(
            select(FollowedArtist.artist_id).where(
                FollowedArtist.user_id == user_id,
                FollowedArtist.artist_id.in_(artist_ids),
            )
        ).all()
        return set(rows)

    def count_artist_followers(self, artist_id: uuid.UUID) -> int:
        count = self._db.scalar(
            select(func.count())
            .select_from(FollowedArtist)
            .where(FollowedArtist.artist_id == artist_id)
        )
        return int(count or 0)

    def list_followed_artists(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        cursor_created_at: datetime | None = None,
        cursor_artist_id: uuid.UUID | None = None,
    ) -> list[FollowedArtist]:
        stmt = select(FollowedArtist).where(FollowedArtist.user_id == user_id)
        if cursor_created_at is not None and cursor_artist_id is not None:
            stmt = stmt.where(
                or_(
                    FollowedArtist.created_at < cursor_created_at,
                    and_(
                        FollowedArtist.created_at == cursor_created_at,
                        FollowedArtist.artist_id < cursor_artist_id,
                    ),
                )
            )
        stmt = stmt.order_by(
            FollowedArtist.created_at.desc(), FollowedArtist.artist_id.desc()
        ).limit(limit)
        return list(self._db.scalars(stmt).all())
