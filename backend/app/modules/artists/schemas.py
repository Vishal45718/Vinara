from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.db.enums import AlbumType

ARTIST_NAME_MAX_LENGTH = 200
ARTIST_BIO_MAX_LENGTH = 2000
AVATAR_KEY_MAX_LENGTH = 512
ALBUM_TITLE_MAX_LENGTH = 300
ALBUM_COVER_KEY_MAX_LENGTH = 512


def _validate_storage_key(value: str) -> str:
    if not value:
        raise ValueError("Storage key cannot be blank.")
    if value.startswith("/") or "\\" in value or ".." in value.split("/"):
        raise ValueError("Invalid storage key.")
    if any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise ValueError("Storage key cannot contain whitespace or control characters.")
    return value


ArtistName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=ARTIST_NAME_MAX_LENGTH)
]
ArtistBio = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=ARTIST_BIO_MAX_LENGTH)
]
AvatarKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=AVATAR_KEY_MAX_LENGTH),
    AfterValidator(_validate_storage_key),
]
AlbumTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=ALBUM_TITLE_MAX_LENGTH)
]
AlbumCoverKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=ALBUM_COVER_KEY_MAX_LENGTH),
    AfterValidator(_validate_storage_key),
]


class ArtistCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ArtistName
    bio: ArtistBio | None = None
    avatar_key: AvatarKey | None = None


class ArtistUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ArtistName | None = None
    bio: ArtistBio | None = None
    avatar_key: AvatarKey | None = None

    @model_validator(mode="after")
    def _reject_null_name(self) -> ArtistUpdate:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null.")
        return self


class ArtistOwnerRead(BaseModel):
    """Full profile returned to the owning artist via /artists/me."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_user_id: UUID
    name: str
    slug: str
    bio: str | None
    avatar_key: str | None
    is_verified: bool
    created_at: datetime
    updated_at: datetime


class ArtistPublicRead(BaseModel):
    """Public profile returned by GET /artists/{artist_id}; hides private owner/storage fields."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    bio: str | None
    avatar_url: str | None = None
    followers: int = 0
    is_followed: bool = False
    is_verified: bool


class AlbumCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: AlbumTitle
    album_type: AlbumType = AlbumType.ALBUM
    release_date: date | None = None
    cover_key: AlbumCoverKey | None = None


class AlbumUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: AlbumTitle | None = None
    album_type: AlbumType | None = None
    release_date: date | None = None
    cover_key: AlbumCoverKey | None = None

    @model_validator(mode="after")
    def _reject_null_required_fields(self) -> AlbumUpdate:
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null.")
        if "album_type" in self.model_fields_set and self.album_type is None:
            raise ValueError("album_type cannot be null.")
        return self


class AlbumOwnerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    artist_id: UUID
    title: str
    album_type: AlbumType
    release_date: date | None
    cover_key: str | None
    created_at: datetime
    updated_at: datetime


class AlbumPublicRead(BaseModel):
    """Public album metadata; songs are populated by catalogue read APIs in T09."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    artist_id: UUID
    title: str
    album_type: AlbumType
    release_date: date | None
    cover_url: str | None = None
    songs: list[dict[str, object]] = Field(default_factory=list)
