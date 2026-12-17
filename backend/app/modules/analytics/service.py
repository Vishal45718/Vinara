from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.analytics.models import ArtistPlayDaily, SongPlayDaily
from app.modules.analytics.schemas import (
    ArtistAnalyticsResponse,
    DailyPlayPoint,
    PlaybackEventIn,
    PlaybackEventsRequest,
    PlaybackEventsResponse,
    RejectedEventOut,
    TopSongPlayItem,
)
from app.modules.analytics.sink import EventSink, NormalizedPlaybackEvent
from app.modules.catalogue.models import Song, SongArtist
from app.modules.observability.service import record_playback_events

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
        record_playback_events(
            accepted=result.accepted,
            duplicates=result.duplicates,
            rejected=len(rejected),
        )
        return PlaybackEventsResponse(
            accepted=result.accepted,
            duplicates=result.duplicates,
            rejected=rejected,
        )


def get_artist_analytics(
    session: Session,
    *,
    artist_id: uuid.UUID,
    from_day: date,
    to_day: date,
) -> ArtistAnalyticsResponse:
    """Return daily valid plays and top songs for ``artist_id`` in ``[from_day, to_day]``."""
    daily_rows = session.execute(
        select(ArtistPlayDaily.day, ArtistPlayDaily.valid_plays)
        .where(
            ArtistPlayDaily.artist_id == artist_id,
            ArtistPlayDaily.day >= from_day,
            ArtistPlayDaily.day <= to_day,
        )
        .order_by(ArtistPlayDaily.day.asc())
    ).all()

    daily = [DailyPlayPoint(day=row.day, valid_plays=int(row.valid_plays)) for row in daily_rows]
    total_valid_plays = sum(point.valid_plays for point in daily)

    top_rows = session.execute(
        select(
            Song.id.label("song_id"),
            Song.title,
            func.coalesce(func.sum(SongPlayDaily.valid_plays), 0).label("valid_plays"),
            func.coalesce(func.sum(SongPlayDaily.unique_listeners), 0).label("unique_listeners"),
        )
        .join(SongArtist, SongArtist.song_id == Song.id)
        .join(SongPlayDaily, SongPlayDaily.song_id == Song.id)
        .where(
            SongArtist.artist_id == artist_id,
            SongPlayDaily.day >= from_day,
            SongPlayDaily.day <= to_day,
        )
        .group_by(Song.id, Song.title)
        .order_by(func.sum(SongPlayDaily.valid_plays).desc(), Song.id.asc())
        .limit(20)
    ).all()

    top_songs = [
        TopSongPlayItem(
            song_id=row.song_id,
            title=row.title,
            valid_plays=int(row.valid_plays),
            unique_listeners=int(row.unique_listeners),
        )
        for row in top_rows
    ]

    return ArtistAnalyticsResponse(
        artist_id=artist_id,
        from_day=from_day,
        to_day=to_day,
        total_valid_plays=total_valid_plays,
        daily=daily,
        top_songs=top_songs,
    )
