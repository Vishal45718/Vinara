"""Database queries for song metadata and artist credits."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.enums import SongArtistRole
from app.modules.catalogue.models import Song, SongArtist
from app.modules.catalogue.schemas import SongCreditInput


class CatalogueRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_active_song(self, song_id: UUID) -> Song | None:
        statement = select(Song).where(Song.id == song_id, Song.deleted_at.is_(None))
        return self._session.scalars(statement).first()

    def get_credits(self, song_id: UUID) -> list[SongArtist]:
        statement = (
            select(SongArtist)
            .where(SongArtist.song_id == song_id)
            .order_by(SongArtist.position, SongArtist.artist_id)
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

    def flush(self) -> None:
        self._session.flush()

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
