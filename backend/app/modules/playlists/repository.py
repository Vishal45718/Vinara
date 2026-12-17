"""Database queries for playlists."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.modules.playlists.models import Playlist, PlaylistSong


class PlaylistRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, playlist: Playlist) -> Playlist:
        self._session.add(playlist)
        self._session.flush()
        return playlist

    def get(self, playlist_id: UUID, *, for_update: bool = False) -> Playlist | None:
        statement = select(Playlist).where(Playlist.id == playlist_id)
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalars(statement).first()

    def list_owned(
        self,
        owner_user_id: UUID,
        *,
        limit: int,
        after: tuple[datetime, UUID] | None = None,
    ) -> list[Playlist]:
        statement = select(Playlist).where(Playlist.owner_user_id == owner_user_id)
        if after is not None:
            statement = statement.where(tuple_(Playlist.updated_at, Playlist.id) < after)
        statement = statement.order_by(Playlist.updated_at.desc(), Playlist.id.desc()).limit(
            limit + 1
        )
        return list(self._session.scalars(statement).all())

    def list_songs(self, playlist_id: UUID) -> list[PlaylistSong]:
        statement = (
            select(PlaylistSong)
            .where(PlaylistSong.playlist_id == playlist_id)
            .order_by(PlaylistSong.position, PlaylistSong.song_id)
        )
        return list(self._session.scalars(statement).all())

    def delete(self, playlist: Playlist) -> None:
        self._session.delete(playlist)
        self._session.flush()
