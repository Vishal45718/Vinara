"""Playlist request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.db.enums import PlaylistVisibility

PlaylistName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
PlaylistDescription = Annotated[str, StringConstraints(max_length=1000)]
PlaylistPosition = Annotated[int, Field(ge=0, le=9_999)]


class PlaylistCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PlaylistName
    description: PlaylistDescription | None = None
    visibility: PlaylistVisibility = PlaylistVisibility.PRIVATE


class PlaylistReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PlaylistName
    description: PlaylistDescription | None
    visibility: PlaylistVisibility


class PlaylistSongAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    song_id: UUID
    position: PlaylistPosition | None = None


class PlaylistSongMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: PlaylistPosition


class PlaylistRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    visibility: PlaylistVisibility
    created_at: datetime
    updated_at: datetime


class PlaylistSongRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    song_id: UUID
    position: int
    added_at: datetime


class PlaylistDetailRead(PlaylistRead):
    songs: list[PlaylistSongRead] = Field(default_factory=list)
