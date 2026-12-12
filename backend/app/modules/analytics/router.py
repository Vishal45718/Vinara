from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import DbSession
from app.core.errors import DomainError
from app.db.enums import UserRole
from app.modules.analytics.schemas import (
    ArtistAnalyticsResponse,
    PlaybackEventsRequest,
    PlaybackEventsResponse,
)
from app.modules.analytics.service import AnalyticsService, get_artist_analytics
from app.modules.analytics.sink import PostgresEventSink
from app.modules.artists.service import ArtistService
from app.modules.auth.deps import get_current_user, require_role
from app.modules.users.models import User

router = APIRouter(prefix="/playback", tags=["analytics"])
artists_analytics_router = APIRouter(prefix="/artists", tags=["analytics"])
_CURRENT_USER = Depends(get_current_user)
_ARTIST_USER = Depends(require_role(UserRole.ARTIST, UserRole.ADMIN))


@router.post("/events", response_model=PlaybackEventsResponse, status_code=status.HTTP_202_ACCEPTED)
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
