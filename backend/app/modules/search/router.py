from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.modules.search.schemas import SearchResponse
from app.modules.search.service import MAX_SEARCH_LIMIT, MAX_SEARCH_QUERY_LENGTH, SearchService
from app.platform.search.base import SearchEntityType
from app.platform.search.postgres import PostgresSearchBackend

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse, dependencies=[Depends(user_rate_limit("search"))])
def search_catalogue(
    db: DbSession,
    q: Annotated[str, Query(min_length=1, max_length=MAX_SEARCH_QUERY_LENGTH)],
    type: Annotated[SearchEntityType, Query()] = "all",
    limit: Annotated[int, Query(ge=1, le=MAX_SEARCH_LIMIT)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchResponse:
    service = SearchService(PostgresSearchBackend(db))
    return service.search(query=q, entity_type=type, limit=limit, offset=offset)
