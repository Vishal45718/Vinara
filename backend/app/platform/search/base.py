from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal, Protocol

SearchEntityType = Literal["all", "songs", "artists", "albums"]


@dataclass(frozen=True)
class SongHit:
    id: uuid.UUID
    title: str
    duration_ms: int | None
    play_count: int
    artist_names: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ArtistHit:
    id: uuid.UUID
    name: str
    slug: str


@dataclass(frozen=True)
class AlbumHit:
    id: uuid.UUID
    title: str
    artist_id: uuid.UUID
    artist_name: str


@dataclass(frozen=True)
class SearchResult:
    songs: list[SongHit] = field(default_factory=list)
    artists: list[ArtistHit] = field(default_factory=list)
    albums: list[AlbumHit] = field(default_factory=list)


class SearchBackend(Protocol):
    """Abstraction over search engines (PostgreSQL FTS/trigram now, OpenSearch later)."""

    def search(
        self,
        query: str,
        *,
        entity_type: SearchEntityType = "all",
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResult: ...
