"""Search interface. PostgreSQL FTS first (T23); OpenSearch later behind the same Protocol."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

EntityType = Literal["song", "artist", "album"]


@dataclass(frozen=True)
class SearchHit:
    entity_type: EntityType
    entity_id: str
    score: float


class SearchBackend(Protocol):
    def search(
        self, *, query: str, types: set[EntityType], limit: int, offset: int
    ) -> list[SearchHit]: ...
