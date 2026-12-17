"""Public service interface for playlist CRUD and visibility checks."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.common.pagination import (
    DEFAULT_PAGE_LIMIT,
    CursorPage,
    decode_timestamp_id_cursor,
    encode_timestamp_id_cursor,
    paginate_items,
)
from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from app.db.enums import PlaylistVisibility
from app.modules.catalogue.service import CatalogueService
from app.modules.playlists.models import Playlist
from app.modules.playlists.repository import PlaylistRepository
from app.modules.playlists.schemas import (
    PlaylistCreate,
    PlaylistDetailRead,
    PlaylistRead,
    PlaylistReplace,
    PlaylistSongAdd,
    PlaylistSongMove,
    PlaylistSongRead,
)

MAX_PLAYLIST_SONGS = 10_000


class PlaylistService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = PlaylistRepository(session)

    def create(self, owner_user_id: UUID, data: PlaylistCreate) -> PlaylistRead:
        playlist = Playlist(
            owner_user_id=owner_user_id,
            name=data.name,
            description=data.description,
            visibility=data.visibility,
        )
        self._repo.add(playlist)
        self._session.commit()
        return PlaylistRead.model_validate(playlist)

    def list_owned(
        self,
        owner_user_id: UUID,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> CursorPage[PlaylistRead]:
        after = decode_timestamp_id_cursor(cursor) if cursor is not None else None
        rows = self._repo.list_owned(owner_user_id, limit=limit, after=after)
        playlists, next_cursor = paginate_items(
            rows,
            limit,
            lambda playlist: encode_timestamp_id_cursor(playlist.updated_at, playlist.id),
        )
        return CursorPage(
            items=[PlaylistRead.model_validate(playlist) for playlist in playlists],
            next_cursor=next_cursor,
        )

    def get(self, playlist_id: UUID, viewer_user_id: UUID | None = None) -> PlaylistDetailRead:
        playlist = self._repo.get(playlist_id)
        if playlist is None:
            raise _playlist_not_found()
        if (
            playlist.visibility is PlaylistVisibility.PRIVATE
            and playlist.owner_user_id != viewer_user_id
        ):
            raise _playlist_not_found()
        return self._detail(playlist)

    def replace(
        self, playlist_id: UUID, actor_user_id: UUID, data: PlaylistReplace
    ) -> PlaylistRead:
        playlist = self._get_mutable(playlist_id, actor_user_id)
        playlist.name = data.name
        playlist.description = data.description
        playlist.visibility = data.visibility
        self._session.flush()
        self._session.commit()
        return PlaylistRead.model_validate(playlist)

    def delete(self, playlist_id: UUID, actor_user_id: UUID) -> None:
        playlist = self._get_mutable(playlist_id, actor_user_id)
        self._repo.delete(playlist)
        self._session.commit()

    def add_song(
        self, playlist_id: UUID, actor_user_id: UUID, data: PlaylistSongAdd
    ) -> PlaylistSongRead:
        playlist = self._get_mutable(playlist_id, actor_user_id)
        if self._repo.get_song(playlist_id, data.song_id) is not None:
            raise ConflictError("The song is already in this playlist.", code="already_in_playlist")

        song_count = self._repo.count_songs(playlist_id)
        if song_count >= MAX_PLAYLIST_SONGS:
            raise ConflictError("This playlist has reached its song limit.", code="playlist_full")
        position = song_count if data.position is None else data.position
        if position > song_count:
            raise _invalid_position()

        # The catalogue service hides missing, deleted, and non-READY songs from public reads.
        CatalogueService(self._session).get_song_detail(data.song_id)
        row = self._repo.insert_song(playlist_id, data.song_id, actor_user_id, position)
        self._touch(playlist)
        self._session.commit()
        return PlaylistSongRead.model_validate(row)

    def remove_song(self, playlist_id: UUID, song_id: UUID, actor_user_id: UUID) -> None:
        playlist = self._get_mutable(playlist_id, actor_user_id)
        row = self._repo.get_song(playlist_id, song_id)
        if row is None:
            raise _playlist_song_not_found()
        self._repo.remove_song(playlist_id, row)
        self._touch(playlist)
        self._session.commit()

    def move_song(
        self,
        playlist_id: UUID,
        song_id: UUID,
        actor_user_id: UUID,
        data: PlaylistSongMove,
    ) -> PlaylistSongRead:
        playlist = self._get_mutable(playlist_id, actor_user_id)
        row = self._repo.get_song(playlist_id, song_id)
        if row is None:
            raise _playlist_song_not_found()
        song_count = self._repo.count_songs(playlist_id)
        if data.position >= song_count:
            raise _invalid_position()
        if row.position != data.position:
            self._repo.move_song(playlist_id, row, data.position)
            self._touch(playlist)
            self._session.commit()
        return PlaylistSongRead.model_validate(row)

    def _get_mutable(self, playlist_id: UUID, actor_user_id: UUID) -> Playlist:
        playlist = self._repo.get(playlist_id, for_update=True)
        if playlist is None:
            raise _playlist_not_found()
        if playlist.owner_user_id == actor_user_id:
            return playlist
        if playlist.visibility is PlaylistVisibility.PRIVATE:
            raise _playlist_not_found()
        raise PermissionDeniedError("Only the playlist owner may change it.")

    def _detail(self, playlist: Playlist) -> PlaylistDetailRead:
        rows = self._repo.list_songs(playlist.id)
        return PlaylistDetailRead(
            **PlaylistRead.model_validate(playlist).model_dump(),
            songs=[PlaylistSongRead.model_validate(row) for row in rows],
        )

    @staticmethod
    def _touch(playlist: Playlist) -> None:
        playlist.updated_at = datetime.now(UTC)


def _playlist_not_found() -> NotFoundError:
    return NotFoundError("Playlist not found.", code="playlist_not_found")


def _playlist_song_not_found() -> NotFoundError:
    return NotFoundError("Song is not in this playlist.", code="playlist_song_not_found")


def _invalid_position() -> ConflictError:
    return ConflictError(
        "The position is outside the current playlist order.", code="invalid_position"
    )
