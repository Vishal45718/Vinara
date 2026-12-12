from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError

from app.modules.analytics.schemas import (
    PlaybackEventIn,
    PlaybackEventsRequest,
    PlaybackEventsResponse,
    RejectedEventOut,
)
from app.modules.analytics.sink import EventSink, NormalizedPlaybackEvent

MAX_OCCURRED_AGE = timedelta(days=30)
MAX_OCCURRED_FUTURE_SKEW = timedelta(minutes=5)


def clamp_occurred_at(occurred_at: datetime, now: datetime) -> datetime:
    aware = occurred_at if occurred_at.tzinfo is not None else occurred_at.replace(tzinfo=UTC)
    earliest = now - MAX_OCCURRED_AGE
    latest = now + MAX_OCCURRED_FUTURE_SKEW
    if aware < earliest:
        return earliest
    if aware > latest:
        return latest
    return aware


def hash_user_agent(user_agent: str | None) -> str | None:
    if not user_agent:
        return None
    return hashlib.sha256(user_agent.encode("utf-8")).hexdigest()


class AnalyticsService:
    """Validates, normalizes, and persists playback event batches."""

    def __init__(self, sink: EventSink) -> None:
        self._sink = sink

    def ingest_events(
        self,
        *,
        user_id: uuid.UUID,
        payload: PlaybackEventsRequest,
        user_agent: str | None = None,
        now: datetime | None = None,
    ) -> PlaybackEventsResponse:
        current_time = now or datetime.now(UTC)
        ua_hash = hash_user_agent(user_agent)

        valid_events: list[NormalizedPlaybackEvent] = []
        rejected: list[RejectedEventOut] = []

        for idx, raw_item in enumerate(payload.events):
            try:
                parsed = PlaybackEventIn.model_validate(raw_item)
            except ValidationError as exc:
                first_err = exc.errors()[0] if exc.errors() else None
                reason = first_err["msg"] if first_err else "Invalid playback event"
                rejected.append(RejectedEventOut(index=idx, reason=reason))
                continue

            valid_events.append(
                NormalizedPlaybackEvent(
                    client_event_id=parsed.client_event_id,
                    user_id=user_id,
                    song_id=parsed.song_id,
                    asset_version=parsed.version,
                    event_type=parsed.event_type,
                    position_ms=parsed.position_ms,
                    played_ms=parsed.played_ms,
                    bitrate_kbps=parsed.bitrate_kbps,
                    session_id=parsed.session_id,
                    occurred_at=clamp_occurred_at(parsed.occurred_at, current_time),
                    received_at=current_time,
                    user_agent_hash=ua_hash,
                )
            )

        result = self._sink.write_batch(valid_events)
        return PlaybackEventsResponse(
            accepted=result.accepted,
            duplicates=result.duplicates,
            rejected=rejected,
        )
