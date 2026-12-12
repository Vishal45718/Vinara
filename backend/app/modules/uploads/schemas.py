"""Request and response schemas for presigned audio upload initialization."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.db.enums import SongAssetStatus, SongStatus
from app.modules.catalogue.schemas import (
    DiscNumber,
    SongCreditInput,
    SongGenre,
    SongLanguage,
    SongTitle,
    TrackNumber,
)

FILE_NAME_MAX_LENGTH = 255
CONTENT_TYPE_MAX_LENGTH = 100


class UploadInitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: SongTitle | None = None
    album_id: UUID | None = None
    track_number: TrackNumber | None = None
    disc_number: DiscNumber = 1
    explicit: bool = False
    genre: SongGenre | None = None
    language: SongLanguage | None = None
    release_date: date | None = None
    artists: list[SongCreditInput] = Field(default_factory=list, max_length=20)

    file_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=FILE_NAME_MAX_LENGTH)
    ]
    content_type: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=CONTENT_TYPE_MAX_LENGTH),
    ]
    size_bytes: Annotated[int, Field(ge=1)]
    song_id: UUID | None = None

    @model_validator(mode="after")
    def _validate_upload_init(self) -> UploadInitRequest:
        if any(ord(ch) < 32 for ch in self.file_name):
            raise ValueError("file_name cannot contain control characters.")
        if self.song_id is None and self.title is None:
            raise ValueError("title is required when creating a new song.")
        return self


class PresignedUploadInstruction(BaseModel):
    method: Literal["PUT"]
    url: str
    headers: dict[str, str]
    expires_at: datetime


class UploadInitResponse(BaseModel):
    song_id: UUID
    version: int
    asset_id: UUID
    upload: PresignedUploadInstruction
    status: SongStatus


class UploadCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID
    sha256: Annotated[
        str | None,
        StringConstraints(
            strip_whitespace=True,
            min_length=64,
            max_length=64,
            pattern=r"^[A-Fa-f0-9]{64}$",
        ),
    ] = None

    @field_validator("sha256")
    @classmethod
    def _lowercase_sha256(cls, value: str | None) -> str | None:
        return value.lower() if value is not None else None


class UploadCompleteResponse(BaseModel):
    song_id: UUID
    status: SongStatus


class UploadRetryResponse(BaseModel):
    song_id: UUID
    asset_id: UUID
    status: SongStatus


class PlayableAssetInfo(BaseModel):
    asset_id: UUID
    version: int
    status: SongAssetStatus
    master_manifest_key: str | None
    ready_bitrates_kbps: tuple[int, ...]
