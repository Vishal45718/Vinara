"""Public service interface for creating and managing song metadata."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from app.db.enums import SongArtistRole, UserRole
from app.modules.artists.service import ArtistService
from app.modules.catalogue.models import Song, SongArtist
from app.modules.catalogue.repository import CatalogueRepository
from app.modules.catalogue.schemas import SongCreate, SongCreditInput, SongUpdate


class CatalogueService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = CatalogueRepository(session)
        self._artists = ArtistService(session)

    def create_draft(self, uploader_user_id: UUID, data: SongCreate) -> Song:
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
