from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class SongSearchHitOut(BaseModel):
    id: uuid.UUID
    title: str
    duration_ms: int | None
    play_count: int
    artist_names: list[str] = Field(default_factory=list)


class ArtistSearchHitOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str


class AlbumSearchHitOut(BaseModel):
    id: uuid.UUID
    title: str
    artist_id: uuid.UUID
    artist_name: str


class SearchResponse(BaseModel):
    query: str
    type: str
    limit: int
    offset: int
    songs: list[SongSearchHitOut] = Field(default_factory=list)
    artists: list[ArtistSearchHitOut] = Field(default_factory=list)
    albums: list[AlbumSearchHitOut] = Field(default_factory=list)
