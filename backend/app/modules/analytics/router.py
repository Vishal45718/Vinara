from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from redis import Redis

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.core.config import get_settings
from app.core.errors import DomainError
from app.db.enums import UserRole
from app.modules.analytics.schemas import (
    ArtistAnalyticsResponse,
    PlaybackEventsRequest,
    PlaybackEventsResponse,
    TrendingResponse,
    TrendingWindow,
)
from app.modules.analytics.service import AnalyticsService, get_artist_analytics
from app.modules.analytics.sink import PostgresEventSink
from app.modules.analytics.trending import get_trending_songs
from app.modules.artists.service import ArtistService
from app.modules.auth.deps import get_current_user, require_role
from app.modules.users.models import User

router = APIRouter(prefix="/playback", tags=["analytics"])
artists_analytics_router = APIRouter(prefix="/artists", tags=["analytics"])
trending_router = APIRouter(prefix="/trending", tags=["analytics"])
_CURRENT_USER = Depends(get_current_user)
_ARTIST_USER = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.post(
    "/events",
    response_model=PlaybackEventsResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(user_rate_limit("events"))],
)
def ingest_playback_events(
    payload: PlaybackEventsRequest,
    db: DbSession,
    current_user: User = _CURRENT_USER,
    user_agent: str | None = Header(default=None),
) -> PlaybackEventsResponse:
    service = AnalyticsService(PostgresEventSink(db))
    return service.ingest_events(
        user_id=current_user.id,
        payload=payload,
        user_agent=user_agent,
    )


@artists_analytics_router.get("/me/analytics", response_model=ArtistAnalyticsResponse)
def read_my_artist_analytics(
    db: DbSession,
    from_day: Annotated[date | None, Query(alias="from")] = None,
    to_day: Annotated[date | None, Query(alias="to")] = None,
    current_user: User = _ARTIST_USER,
) -> ArtistAnalyticsResponse:
    today = datetime.now(UTC).date()
    resolved_to = to_day or today
    resolved_from = from_day or (resolved_to - timedelta(days=29))
    if resolved_from > resolved_to:
        raise DomainError("`from` must be on or before `to`", code="invalid_date_range")

    artist = ArtistService(db).get_my_profile(current_user.id)
    return get_artist_analytics(
        db,
        artist_id=artist.id,
        from_day=resolved_from,
        to_day=resolved_to,
    )


@trending_router.get("", response_model=TrendingResponse)
def read_trending_songs(
    db: DbSession,
    window: Annotated[TrendingWindow, Query()] = "7d",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> TrendingResponse:
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        return get_trending_songs(db, window=window, limit=limit, redis_client=redis_client)
    finally:
        redis_client.close()
