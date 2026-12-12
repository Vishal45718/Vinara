from __future__ import annotations

from fastapi import APIRouter, Depends, Header, status

from app.api.deps import DbSession
from app.modules.analytics.schemas import PlaybackEventsRequest, PlaybackEventsResponse
from app.modules.analytics.service import AnalyticsService
from app.modules.analytics.sink import PostgresEventSink
from app.modules.auth.deps import get_current_user
from app.modules.users.models import User

router = APIRouter(prefix="/playback", tags=["analytics"])
_CURRENT_USER = Depends(get_current_user)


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
