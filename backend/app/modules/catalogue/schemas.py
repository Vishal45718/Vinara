"""Song metadata request and response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.db.enums import AlbumType, SongArtistRole, SongStatus

SONG_TITLE_MAX_LENGTH = 300
SONG_GENRE_MAX_LENGTH = 100
SONG_LANGUAGE_MAX_LENGTH = 35
SMALLINT_MAX = 32_767

SongTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SONG_TITLE_MAX_LENGTH)
]
SongGenre = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SONG_GENRE_MAX_LENGTH)
]
SongLanguage = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=SONG_LANGUAGE_MAX_LENGTH),
]
TrackNumber = Annotated[int, Field(ge=1, le=SMALLINT_MAX)]
DiscNumber = Annotated[int, Field(ge=1, le=SMALLINT_MAX)]
CreditPosition = Annotated[int, Field(ge=0, le=SMALLINT_MAX)]


class SongCreditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artist_id: UUID
    role: SongArtistRole
    position: CreditPosition = 0


class SongCreate(BaseModel):
    """Draft metadata accepted by CatalogueService for upload-init callers."""

    model_config = ConfigDict(extra="forbid")

    title: SongTitle
    album_id: UUID | None = None
    track_number: TrackNumber | None = None
    disc_number: DiscNumber = 1
    explicit: bool = False
    genre: SongGenre | None = None
    language: SongLanguage | None = None
    release_date: date | None = None
    artists: list[SongCreditInput] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _validate_artist_credits(self) -> SongCreate:
        artist_ids = [credit.artist_id for credit in self.artists]
        if len(artist_ids) != len(set(artist_ids)):
            raise ValueError("Each artist may appear only once in the credits.")
        primary_count = sum(credit.role is SongArtistRole.PRIMARY for credit in self.artists)
        if self.artists and primary_count != 1:
            raise ValueError("Exactly one primary artist is required.")
        return self


class SongUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: SongTitle | None = None
    album_id: UUID | None = None
    track_number: TrackNumber | None = None
    disc_number: DiscNumber | None = None
    explicit: bool | None = None
    genre: SongGenre | None = None
    language: SongLanguage | None = None
    release_date: date | None = None
    artists: list[SongCreditInput] | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def _validate_update(self) -> SongUpdate:
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null.")
        if "disc_number" in self.model_fields_set and self.disc_number is None:
            raise ValueError("disc_number cannot be null.")
        if "explicit" in self.model_fields_set and self.explicit is None:
            raise ValueError("explicit cannot be null.")
        if "artists" in self.model_fields_set:
            if self.artists is None:
                raise ValueError("artists cannot be null.")
            artist_ids = [credit.artist_id for credit in self.artists]
            if len(artist_ids) != len(set(artist_ids)):
                raise ValueError("Each artist may appear only once in the credits.")
            primary_count = sum(credit.role is SongArtistRole.PRIMARY for credit in self.artists)
            if primary_count != 1:
                raise ValueError("Exactly one primary artist is required.")
        return self


class SongCreditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    artist_id: UUID
    role: SongArtistRole
    position: int


class SongMetadataRead(BaseModel):
    """Owner-facing metadata returned after a song metadata mutation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    album_id: UUID | None
    uploader_user_id: UUID
    title: str
    track_number: int | None
    disc_number: int
    duration_ms: int | None
    explicit: bool
    genre: str | None
    language: str | None
    release_date: date | None
    status: SongStatus
    status_reason: str | None
    artists: list[SongCreditRead] = Field(default_factory=list)
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SongArtistSummary(BaseModel):
    """Public artist credit summary embedded in song and album read DTOs."""

    id: UUID
    name: str
    role: SongArtistRole


class SongAlbumSummary(BaseModel):
    """Public album summary embedded in song read DTOs."""

    id: UUID
    title: str
    cover_url: str | None = None
    track_number: int | None = None


class SongPublicRead(BaseModel):
    """Public song representation (hides internal status and uploader fields)."""

    id: UUID
    title: str
    duration_ms: int | None
    explicit: bool
    genre: str | None
    language: str | None
    release_date: date | None
    artists: list[SongArtistSummary]
    album: SongAlbumSummary | None
    liked: bool = False
    play_count: int


class SongOwnerDetailRead(SongPublicRead):
    """Owner/admin song view exposing processing status and failure reason."""

    status: SongStatus
    status_reason: str | None


class ArtistDashboardSongRead(SongOwnerDetailRead):
    """Dashboard song entry for `/artists/me/songs` including track slot and timestamps."""

    track_number: int | None
    disc_number: int
    created_at: datetime
    updated_at: datetime


class AlbumSongRead(BaseModel):
    """Ordered READY track entry returned inside `AlbumPublicRead`."""

    id: UUID
    title: str
    track_number: int | None
    disc_number: int
    duration_ms: int | None
    explicit: bool
    artists: list[SongArtistSummary]
    liked: bool = False
    play_count: int


class AlbumPublicRead(BaseModel):
    """Public album metadata with ordered READY songs."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    artist_id: UUID
    title: str
    album_type: AlbumType
    release_date: date | None
    cover_url: str | None = None
    songs: list[AlbumSongRead] = Field(default_factory=list)


class DiscoveryArtistSummary(BaseModel):
    """Minimal artist summary embedded in discovery album responses."""

    id: UUID
    name: str


class NewReleaseAlbumRead(BaseModel):
    """Public album summary for new releases and related albums."""

    id: UUID
    title: str
    album_type: AlbumType
    release_date: date | None
    cover_url: str | None = None
    artist: DiscoveryArtistSummary


class ArtistTopSongsResponse(BaseModel):
    """Top songs for an artist."""

    items: list[SongPublicRead]


class RelatedAlbumsResponse(BaseModel):
    """Related albums for a given album."""

    items: list[NewReleaseAlbumRead]
