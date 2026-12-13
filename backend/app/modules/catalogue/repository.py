"""Database queries for song metadata and artist credits."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, tuple_
from sqlalchemy.orm import Session

from app.db.enums import SongArtistRole, SongStatus
from app.modules.catalogue.models import Song, SongArtist
from app.modules.catalogue.schemas import SongCreditInput


class CatalogueRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_active_song(self, song_id: UUID, *, for_update: bool = False) -> Song | None:
        statement = select(Song).where(Song.id == song_id, Song.deleted_at.is_(None))
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalars(statement).first()

    def get_credits(self, song_id: UUID) -> list[SongArtist]:
        statement = (
            select(SongArtist)
            .where(SongArtist.song_id == song_id)
            .order_by(SongArtist.position, SongArtist.artist_id)
        )
        return list(self._session.scalars(statement).all())

    def get_credits_for_songs(self, song_ids: Collection[UUID]) -> dict[UUID, list[SongArtist]]:
        """Batch-load ordered credits keyed by `song_id` to prevent N+1 queries."""
        if not song_ids:
            return {}
        statement = (
            select(SongArtist)
            .where(SongArtist.song_id.in_(song_ids))
            .order_by(SongArtist.song_id, SongArtist.position, SongArtist.artist_id)
        )
        grouped: dict[UUID, list[SongArtist]] = {song_id: [] for song_id in song_ids}
        for credit in self._session.scalars(statement).all():
            grouped.setdefault(credit.song_id, []).append(credit)
        return grouped

    def list_ready_songs_by_artist(
        self,
        artist_id: UUID,
        *,
        limit: int,
        after: tuple[datetime, UUID] | None = None,
    ) -> list[Song]:
        """Return `limit + 1` active READY songs for an artist in keyset order."""
        statement = (
            select(Song)
            .join(SongArtist, SongArtist.song_id == Song.id)
            .where(
                SongArtist.artist_id == artist_id,
                Song.deleted_at.is_(None),
                Song.status == SongStatus.READY,
            )
        )
        if after is not None:
            statement = statement.where(tuple_(Song.created_at, Song.id) < after)
        statement = statement.order_by(Song.created_at.desc(), Song.id.desc()).limit(limit + 1)
        return list(self._session.scalars(statement).all())

    def list_owned_songs(
        self,
        uploader_user_id: UUID,
        owner_artist_id: UUID,
        *,
        status: SongStatus | None = None,
        album_id: UUID | None = None,
        limit: int,
        after: tuple[datetime, UUID] | None = None,
    ) -> list[Song]:
        """Return `limit + 1` active songs owned by `uploader_user_id` + `owner_artist_id`."""
        statement = (
            select(Song)
            .join(SongArtist, SongArtist.song_id == Song.id)
            .where(
                Song.deleted_at.is_(None),
                Song.uploader_user_id == uploader_user_id,
                SongArtist.artist_id == owner_artist_id,
                SongArtist.role == SongArtistRole.PRIMARY,
            )
        )
        if status is not None:
            statement = statement.where(Song.status == status)
        if album_id is not None:
            statement = statement.where(Song.album_id == album_id)
        if after is not None:
            statement = statement.where(tuple_(Song.created_at, Song.id) < after)
        statement = statement.order_by(Song.created_at.desc(), Song.id.desc()).limit(limit + 1)
        return list(self._session.scalars(statement).all())

    def list_ready_songs_by_album(self, album_id: UUID) -> list[Song]:
        """Return active READY songs for an album ordered by disc and track number."""
        statement = (
            select(Song)
            .where(
                Song.album_id == album_id,
                Song.deleted_at.is_(None),
                Song.status == SongStatus.READY,
            )
            .order_by(
                Song.disc_number.asc(),
                Song.track_number.asc().nulls_last(),
                Song.created_at.asc(),
                Song.id.asc(),
            )
        )
        return list(self._session.scalars(statement).all())

    def get_primary_credit(self, song_id: UUID) -> SongArtist | None:
        statement = select(SongArtist).where(
            SongArtist.song_id == song_id,
            SongArtist.role == SongArtistRole.PRIMARY,
        )
        return self._session.scalars(statement).first()

    def add_song(self, song: Song, credits: list[SongCreditInput]) -> Song:
        self._session.add(song)
        self._session.flush()
        self._insert_credits(song.id, credits)
        self._session.flush()
        return song

    def replace_credits(self, song_id: UUID, credits: list[SongCreditInput]) -> None:
        self._session.execute(delete(SongArtist).where(SongArtist.song_id == song_id))
        self._session.flush()
        self._insert_credits(song_id, credits)

    def delete_song(self, song: Song) -> None:
        self._session.delete(song)
        self._session.flush()

    def flush(self) -> None:
        self._session.flush()

    def list_artist_top_songs(self, artist_id: UUID, *, limit: int) -> list[Song]:
        """Return active READY songs credited to `artist_id`, ordered by play_count DESC."""
        statement = (
            select(Song)
            .join(SongArtist, SongArtist.song_id == Song.id)
            .where(
                SongArtist.artist_id == artist_id,
                Song.status == SongStatus.READY,
                Song.deleted_at.is_(None),
            )
            .order_by(Song.play_count.desc(), Song.created_at.desc(), Song.id.desc())
            .limit(limit)
        )
        return list(self._session.scalars(statement).all())

    def list_ready_album_ids(self) -> set[UUID]:
        """Return album IDs that have at least one active READY song."""
        statement = (
            select(Song.album_id)
            .where(
                Song.album_id.is_not(None),
                Song.status == SongStatus.READY,
                Song.deleted_at.is_(None),
            )
            .distinct()
        )
        return {
            album_id for album_id in self._session.scalars(statement).all() if album_id is not None
        }

    def _insert_credits(self, song_id: UUID, credits: list[SongCreditInput]) -> None:
        self._session.add_all(
            [
                SongArtist(
                    song_id=song_id,
                    artist_id=credit.artist_id,
                    role=credit.role,
                    position=credit.position,
                )
                for credit in credits
            ]
        )
