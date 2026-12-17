"""Database queries for playlists."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, tuple_, update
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
            .execution_options(populate_existing=True)
        )
        return list(self._session.scalars(statement).all())

    def count_songs(self, playlist_id: UUID) -> int:
        statement = (
            select(func.count())
            .select_from(PlaylistSong)
            .where(PlaylistSong.playlist_id == playlist_id)
        )
        return self._session.scalar(statement) or 0

    def get_song(self, playlist_id: UUID, song_id: UUID) -> PlaylistSong | None:
        statement = (
            select(PlaylistSong)
            .where(PlaylistSong.playlist_id == playlist_id, PlaylistSong.song_id == song_id)
            .execution_options(populate_existing=True)
        )
        return self._session.scalars(statement).first()

    def insert_song(
        self, playlist_id: UUID, song_id: UUID, owner_user_id: UUID, position: int
    ) -> PlaylistSong:
        self._session.execute(
            update(PlaylistSong)
            .where(PlaylistSong.playlist_id == playlist_id, PlaylistSong.position >= position)
            .values(position=PlaylistSong.position + 1)
            .execution_options(synchronize_session=False)
        )
        row = PlaylistSong(
            playlist_id=playlist_id,
            song_id=song_id,
            added_by=owner_user_id,
            position=position,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def remove_song(self, playlist_id: UUID, row: PlaylistSong) -> None:
        removed_position = row.position
        self._session.delete(row)
        self._session.flush()
        self._session.execute(
            update(PlaylistSong)
            .where(
                PlaylistSong.playlist_id == playlist_id,
                PlaylistSong.position > removed_position,
            )
            .values(position=PlaylistSong.position - 1)
            .execution_options(synchronize_session=False)
        )

    def move_song(self, playlist_id: UUID, row: PlaylistSong, new_position: int) -> None:
        old_position = row.position
        if new_position < old_position:
            self._session.execute(
                update(PlaylistSong)
                .where(
                    PlaylistSong.playlist_id == playlist_id,
                    PlaylistSong.position >= new_position,
                    PlaylistSong.position < old_position,
                )
                .values(position=PlaylistSong.position + 1)
                .execution_options(synchronize_session=False)
            )
        elif new_position > old_position:
            self._session.execute(
                update(PlaylistSong)
                .where(
                    PlaylistSong.playlist_id == playlist_id,
                    PlaylistSong.position > old_position,
                    PlaylistSong.position <= new_position,
                )
                .values(position=PlaylistSong.position - 1)
                .execution_options(synchronize_session=False)
            )
        row.position = new_position
        self._session.flush()

    def delete(self, playlist: Playlist) -> None:
        self._session.delete(playlist)
        self._session.flush()
