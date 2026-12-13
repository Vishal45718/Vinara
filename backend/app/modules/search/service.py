from __future__ import annotations

from app.modules.search.schemas import (
    AlbumSearchHitOut,
    ArtistSearchHitOut,
    SearchResponse,
    SongSearchHitOut,
)
from app.platform.search.base import SearchBackend, SearchEntityType

MAX_SEARCH_QUERY_LENGTH = 100
MAX_SEARCH_LIMIT = 50


class SearchService:
    """Delegates catalogue search to the configured ``SearchBackend``."""

    def __init__(self, backend: SearchBackend) -> None:
        self._backend = backend

    def search(
        self,
        *,
        query: str,
        entity_type: SearchEntityType = "all",
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResponse:
        normalized = query.strip()[:MAX_SEARCH_QUERY_LENGTH]
        capped_limit = max(1, min(limit, MAX_SEARCH_LIMIT))
        capped_offset = max(0, offset)

        result = self._backend.search(
            normalized,
            entity_type=entity_type,
            limit=capped_limit,
            offset=capped_offset,
        )
        return SearchResponse(
            query=normalized,
            type=entity_type,
            limit=capped_limit,
            offset=capped_offset,
            songs=[
                SongSearchHitOut(
                    id=s.id,
                    title=s.title,
                    duration_ms=s.duration_ms,
                    play_count=s.play_count,
                    artist_names=s.artist_names,
                )
                for s in result.songs
            ],
            artists=[ArtistSearchHitOut(id=a.id, name=a.name, slug=a.slug) for a in result.artists],
            albums=[
                AlbumSearchHitOut(
                    id=al.id,
                    title=al.title,
                    artist_id=al.artist_id,
                    artist_name=al.artist_name,
                )
                for al in result.albums
            ],
        )
