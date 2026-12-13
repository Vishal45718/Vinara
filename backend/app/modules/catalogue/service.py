"""Public service interface for creating and managing song metadata."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.pagination import (
    DEFAULT_PAGE_LIMIT,
    CursorPage,
    decode_timestamp_id_cursor,
    encode_timestamp_id_cursor,
    paginate_items,
)
from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from app.db.enums import SongArtistRole, SongStatus, UserRole
from app.modules.artists.service import ArtistService
from app.modules.catalogue.models import Song, SongArtist
from app.modules.catalogue.repository import CatalogueRepository
from app.modules.catalogue.schemas import (
    AlbumPublicRead,
    AlbumSongRead,
    ArtistDashboardSongRead,
    ArtistTopSongsResponse,
    DiscoveryArtistSummary,
    NewReleaseAlbumRead,
    RelatedAlbumsResponse,
    SongAlbumSummary,
    SongArtistSummary,
    SongCreate,
    SongCreditInput,
    SongOwnerDetailRead,
    SongPublicRead,
    SongUpdate,
)
from app.modules.users.models import User


class CatalogueService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = CatalogueRepository(session)
        self._artists = ArtistService(session)

    def create_draft(
        self, uploader_user_id: UUID, data: SongCreate, *, commit: bool = True
    ) -> Song:
        """Create a metadata draft with a required primary artist and optional credits."""
        owner_artist = self._artists.get_owned_by(uploader_user_id)
        if owner_artist is None:
            raise NotFoundError("Artist profile not found.", code="artist_not_found")
        credits = data.artists or [
            SongCreditInput(artist_id=owner_artist.id, role=SongArtistRole.PRIMARY)
        ]
        self._validate_credits(credits, owner_artist.id)
        self._validate_album(data.album_id, owner_artist.id)

        song = Song(
            album_id=data.album_id,
            uploader_user_id=uploader_user_id,
            title=data.title,
            track_number=data.track_number,
            disc_number=data.disc_number,
            explicit=data.explicit,
            genre=data.genre,
            language=data.language,
            release_date=data.release_date,
        )
        try:
            with self._session.begin_nested():
                self._repo.add_song(song, credits)
        except IntegrityError as exc:
            if _constraint_name(exc) == "uq_songs_album_disc_track":
                raise _track_conflict() from exc
            raise
        if commit:
            self._session.commit()
        return song

    def require_owned_song(self, song_id: UUID, actor_user_id: UUID) -> Song:
        """Public inter-module helper: return active song or raise 404/403."""
        song = self._get_active_song(song_id)
        self._require_owner(song, actor_user_id)
        return song

    def get_active_song_or_raise(self, song_id: UUID) -> Song:
        """Public inter-module helper: return non-deleted Song or raise 404 `song_not_found`."""
        return self._get_active_song(song_id)

    def get_song_for_processing(self, song_id: UUID, *, for_update: bool = False) -> Song | None:
        """Public inter-module helper for worker tasks (returns active song or None)."""
        return self._repo.get_active_song(song_id, for_update=for_update)

    def require_song_for_retry(
        self, song_id: UUID, actor_user_id: UUID, role: UserRole, *, for_update: bool = False
    ) -> Song:
        """Public inter-module helper for upload retry (owner artist or admin)."""
        song = self._repo.get_active_song(song_id, for_update=for_update)
        if song is None:
            raise _song_not_found()
        if role is not UserRole.ADMIN:
            self._require_owner(song, actor_user_id)
        return song

    def set_duration_ms(self, song: Song, duration_ms: int, *, commit: bool = False) -> Song:
        """Update song duration after audio probe validation (preserves READY v1 if v2 probes)."""
        if song.status is SongStatus.PROCESSING:
            song.duration_ms = duration_ms
            self._repo.flush()
            if commit:
                self._session.commit()
        return song

    def publish_ready_song(
        self,
        song: Song,
        *,
        active_asset_id: UUID,
        duration_ms: int,
        set_active: bool = True,
        commit: bool = False,
    ) -> Song:
        """Promote a song to READY and optionally activate `active_asset_id` cleanly."""
        song.status = SongStatus.READY
        song.status_reason = None
        if set_active:
            song.active_asset_id = active_asset_id
            song.duration_ms = duration_ms
        self._repo.flush()
        if commit:
            self._session.commit()
        return song

    def delete_abandoned_draft(self, song_id: UUID, *, commit: bool = False) -> bool:
        """Delete an abandoned UPLOADING draft song after its pending upload was cleaned."""
        song = self._repo.get_active_song(song_id, for_update=True)
        if song is None or song.status is not SongStatus.UPLOADING:
            return False
        self._repo.delete_song(song)
        if commit:
            self._session.commit()
        return True

    def set_upload_status(
        self,
        song: Song,
        status: SongStatus,
        *,
        status_reason: str | None = None,
        commit: bool = False,
    ) -> Song:
        """Update a song's processing status on behalf of the uploads module."""
        song.status = status
        song.status_reason = status_reason
        self._repo.flush()
        if commit:
            self._session.commit()
        return song

    def get_song(self, song_id: UUID, actor_user_id: UUID, role: UserRole) -> Song:
        """Read an active song for its owner or an administrator."""
        song = self._get_active_song(song_id)
        if role is not UserRole.ADMIN and not self._owns_song(song, actor_user_id):
            raise _song_not_found()
        return song

    def get_credits(self, song_id: UUID) -> list[SongArtist]:
        """Return the ordered artist credits for an active song."""
        self._get_active_song(song_id)
        return self._repo.get_credits(song_id)

    def get_song_detail(
        self, song_id: UUID, actor: User | None = None
    ) -> SongPublicRead | SongOwnerDetailRead:
        """Return public song detail (READY only), or owner/admin detail including status."""
        song = self._get_active_song(song_id)
        can_view_internal = actor is not None and (
            actor.role is UserRole.ADMIN or self._owns_song(song, actor.id)
        )
        if song.status is not SongStatus.READY and not can_view_internal:
            raise _song_not_found()

        song_dto = self._build_song_dtos([song])[0]
        if can_view_internal:
            return SongOwnerDetailRead(
                **song_dto.model_dump(),
                status=song.status,
                status_reason=song.status_reason,
            )
        return song_dto

    def list_artist_songs(
        self,
        artist_id: UUID,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> CursorPage[SongPublicRead]:
        """Return cursor-paginated active READY songs for an existing artist."""
        self._artists.get_public_profile(artist_id)
        after = decode_timestamp_id_cursor(cursor) if cursor is not None else None
        rows = self._repo.list_ready_songs_by_artist(artist_id, limit=limit, after=after)
        songs, next_cursor = paginate_items(
            rows,
            limit,
            lambda song: encode_timestamp_id_cursor(song.created_at, song.id),
        )
        return CursorPage(items=self._build_song_dtos(songs), next_cursor=next_cursor)

    def list_my_songs(
        self,
        actor_user_id: UUID,
        *,
        status: SongStatus | None = None,
        album_id: UUID | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> CursorPage[ArtistDashboardSongRead]:
        """Return cursor-paginated active songs owned by the caller across all statuses."""
        owner_artist = self._artists.get_owned_by(actor_user_id)
        if owner_artist is None:
            raise NotFoundError("Artist profile not found.", code="artist_not_found")
        after = decode_timestamp_id_cursor(cursor) if cursor is not None else None
        rows = self._repo.list_owned_songs(
            actor_user_id,
            owner_artist.id,
            status=status,
            album_id=album_id,
            limit=limit,
            after=after,
        )
        songs, next_cursor = paginate_items(
            rows,
            limit,
            lambda song: encode_timestamp_id_cursor(song.created_at, song.id),
        )
        public_dtos = self._build_song_dtos(songs)
        items = [
            ArtistDashboardSongRead(
                **dto.model_dump(),
                status=song.status,
                status_reason=song.status_reason,
                track_number=song.track_number,
                disc_number=song.disc_number,
                created_at=song.created_at,
                updated_at=song.updated_at,
            )
            for song, dto in zip(songs, public_dtos, strict=True)
        ]
        return CursorPage(items=items, next_cursor=next_cursor)

    def get_public_album(self, album_id: UUID) -> AlbumPublicRead:
        """Return public album metadata with ordered active READY tracks."""
        album = self._artists.get_album(album_id)
        songs = self._repo.list_ready_songs_by_album(album_id)
        credits_by_song, artists_by_id = self._load_credits_and_artists(songs)
        album_songs = [
            AlbumSongRead(
                id=song.id,
                title=song.title,
                track_number=song.track_number,
                disc_number=song.disc_number,
                duration_ms=song.duration_ms,
                explicit=song.explicit,
                artists=self._artist_summaries(credits_by_song.get(song.id, []), artists_by_id),
                liked=False,
                play_count=song.play_count,
            )
            for song in songs
        ]
        return AlbumPublicRead(
            id=album.id,
            artist_id=album.artist_id,
            title=album.title,
            album_type=album.album_type,
            release_date=album.release_date,
            cover_url=None,
            songs=album_songs,
        )

    def list_new_releases(
        self,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> CursorPage[NewReleaseAlbumRead]:
        """Return cursor-paginated albums that have at least one active READY song."""
        decoded_cursor = decode_timestamp_id_cursor(cursor) if cursor is not None else None
        ready_album_ids = self._repo.list_ready_album_ids()
        rows = self._artists.list_ready_albums(
            ready_album_ids,
            limit=limit,
            cursor=decoded_cursor,
        )
        page_rows, next_cursor = paginate_items(
            rows,
            limit=limit,
            cursor_for=lambda album: encode_timestamp_id_cursor(album.created_at, album.id),
        )
        artists_by_id = self._artists.get_public_profiles({album.artist_id for album in page_rows})
        items = [
            NewReleaseAlbumRead(
                id=album.id,
                title=album.title,
                album_type=album.album_type,
                release_date=album.release_date,
                cover_url=None,
                artist=DiscoveryArtistSummary(
                    id=album.artist_id,
                    name=artists_by_id[album.artist_id].name
                    if album.artist_id in artists_by_id
                    else "Unknown Artist",
                ),
            )
            for album in page_rows
        ]
        return CursorPage(items=items, next_cursor=next_cursor)

    def list_artist_top_songs(self, artist_id: UUID, *, limit: int = 10) -> ArtistTopSongsResponse:
        """Return top active READY songs for `artist_id`, ordered by play_count DESC."""
        self._artists.get_public_profile(artist_id)
        songs = self._repo.list_artist_top_songs(artist_id, limit=limit)
        return ArtistTopSongsResponse(items=self._build_song_dtos(songs))

    def list_related_albums(self, album_id: UUID, *, limit: int = 10) -> RelatedAlbumsResponse:
        """Return related albums by the same artist that have at least one active READY song."""
        album = self._artists.get_album(album_id)
        ready_album_ids = self._repo.list_ready_album_ids()
        related = self._artists.list_related_albums(
            artist_id=album.artist_id,
            exclude_album_id=album.id,
            ready_album_ids=ready_album_ids,
            limit=limit,
        )
        artist = self._artists.get_public_profile(album.artist_id)
        items = [
            NewReleaseAlbumRead(
                id=item.id,
                title=item.title,
                album_type=item.album_type,
                release_date=item.release_date,
                cover_url=None,
                artist=DiscoveryArtistSummary(id=artist.id, name=artist.name),
            )
            for item in related
        ]
        return RelatedAlbumsResponse(items=items)

    def _build_song_dtos(self, songs: list[Song]) -> list[SongPublicRead]:
        if not songs:
            return []
        credits_by_song, artists_by_id = self._load_credits_and_artists(songs)
        album_ids = {song.album_id for song in songs if song.album_id is not None}
        albums_by_id = self._artists.get_albums_by_ids(album_ids)

        dtos: list[SongPublicRead] = []
        for song in songs:
            album_summary: SongAlbumSummary | None = None
            if song.album_id is not None and (album := albums_by_id.get(song.album_id)) is not None:
                album_summary = SongAlbumSummary(
                    id=album.id,
                    title=album.title,
                    cover_url=None,
                    track_number=song.track_number,
                )
            dtos.append(
                SongPublicRead(
                    id=song.id,
                    title=song.title,
                    duration_ms=song.duration_ms,
                    explicit=song.explicit,
                    genre=song.genre,
                    language=song.language,
                    release_date=song.release_date,
                    artists=self._artist_summaries(credits_by_song.get(song.id, []), artists_by_id),
                    album=album_summary,
                    liked=False,
                    play_count=song.play_count,
                )
            )
        return dtos

    def _load_credits_and_artists(
        self, songs: list[Song]
    ) -> tuple[dict[UUID, list[SongArtist]], dict[UUID, str]]:
        if not songs:
            return {}, {}
        song_ids = [song.id for song in songs]
        credits_by_song = self._repo.get_credits_for_songs(song_ids)
        artist_ids = {
            credit.artist_id for credits in credits_by_song.values() for credit in credits
        }
        artists_by_id = {
            artist_id: artist.name
            for artist_id, artist in self._artists.get_public_profiles(artist_ids).items()
        }
        return credits_by_song, artists_by_id

    @staticmethod
    def _artist_summaries(
        credits: list[SongArtist], artists_by_id: dict[UUID, str]
    ) -> list[SongArtistSummary]:
        return [
            SongArtistSummary(
                id=credit.artist_id,
                name=artists_by_id.get(credit.artist_id, ""),
                role=credit.role,
            )
            for credit in credits
            if credit.artist_id in artists_by_id
        ]

    def update_song(self, song_id: UUID, actor_user_id: UUID, data: SongUpdate) -> Song:
        song = self._get_active_song(song_id)
        self._require_owner(song, actor_user_id)
        fields = data.model_fields_set
        owner_artist = self._artists.get_owned_by(actor_user_id)
        if owner_artist is None:
            raise PermissionDeniedError("Only the owning artist can edit this song.")

        credit_inputs: list[SongCreditInput] | None = None
        if "artists" in fields:
            credit_inputs = data.artists
            assert credit_inputs is not None
            self._validate_credits(credit_inputs, owner_artist.id)
        target_album_id = data.album_id if "album_id" in fields else song.album_id
        self._validate_album(target_album_id, owner_artist.id)

        try:
            with self._session.begin_nested():
                for field in fields - {"artists"}:
                    setattr(song, field, getattr(data, field))
                if credit_inputs is not None:
                    self._repo.replace_credits(song.id, credit_inputs)
                self._repo.flush()
        except IntegrityError as exc:
            if _constraint_name(exc) == "uq_songs_album_disc_track":
                raise _track_conflict() from exc
            raise
        self._session.commit()
        self._session.refresh(song)
        return song

    def soft_delete_song(self, song_id: UUID, actor_user_id: UUID, role: UserRole) -> None:
        song = self._get_active_song(song_id)
        if role is not UserRole.ADMIN:
            self._require_owner(song, actor_user_id)
        song.deleted_at = datetime.now(UTC)
        self._repo.flush()
        self._session.commit()

    def _get_active_song(self, song_id: UUID) -> Song:
        song = self._repo.get_active_song(song_id)
        if song is None:
            raise _song_not_found()
        return song

    def _owns_song(self, song: Song, actor_user_id: UUID) -> bool:
        owner_artist = self._artists.get_owned_by(actor_user_id)
        primary = self._repo.get_primary_credit(song.id)
        return (
            owner_artist is not None
            and song.uploader_user_id == actor_user_id
            and primary is not None
            and primary.artist_id == owner_artist.id
        )

    def _require_owner(self, song: Song, actor_user_id: UUID) -> None:
        if not self._owns_song(song, actor_user_id):
            raise PermissionDeniedError("Only the owning artist can modify this song.")

    def _validate_credits(self, credits: list[SongCreditInput], owner_artist_id: UUID) -> None:
        primary = next(credit for credit in credits if credit.role is SongArtistRole.PRIMARY)
        if primary.artist_id != owner_artist_id:
            raise PermissionDeniedError("The primary artist must be the artist profile you own.")
        for credit in credits:
            self._artists.get_public_profile(credit.artist_id)

    def _validate_album(self, album_id: UUID | None, owner_artist_id: UUID) -> None:
        if album_id is None:
            return
        album = self._artists.get_album(album_id)
        if album.artist_id != owner_artist_id:
            raise PermissionDeniedError("Songs may only be added to an album owned by the artist.")


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _track_conflict() -> ConflictError:
    return ConflictError(
        "The album already has a song on this disc and track number.", code="track_conflict"
    )


def _song_not_found() -> NotFoundError:
    return NotFoundError("Song not found.", code="song_not_found")
