from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime, timedelta

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import SongStatus
from app.modules.analytics.models import SongPlayDaily
from app.modules.analytics.schemas import TrendingResponse, TrendingSongItem, TrendingWindow
from app.modules.artists.models import Artist
from app.modules.catalogue.models import Song, SongArtist

TRENDING_CACHE_TTL_SECONDS = 300
_WINDOW_DAYS: dict[TrendingWindow, int] = {"1d": 1, "7d": 7, "30d": 30}


def _cache_key(window: TrendingWindow, limit: int) -> str:
    return f"sonara:trending:{window}:{limit}"


def get_trending_songs(
    session: Session,
    *,
    window: TrendingWindow = "7d",
    limit: int = 20,
    redis_client: Redis | None = None,
) -> TrendingResponse:
    """Return trending READY songs for ``window`` (cached in Redis for 5 min)."""
    key = _cache_key(window, limit)
    if redis_client is not None:
        try:
            cached = redis_client.get(key)
            if isinstance(cached, str | bytes):
                return TrendingResponse.model_validate_json(cached)
        except RedisError:
            pass

    today = datetime.now(UTC).date()
    start_day = today - timedelta(days=_WINDOW_DAYS[window] - 1)

    rows = session.execute(
        select(
            Song.id.label("song_id"),
            Song.title,
            Song.duration_ms,
            func.coalesce(func.sum(SongPlayDaily.valid_plays), 0).label("valid_plays"),
        )
        .join(SongPlayDaily, SongPlayDaily.song_id == Song.id)
        .where(
            Song.status == SongStatus.READY,
            Song.deleted_at.is_(None),
            SongPlayDaily.day >= start_day,
            SongPlayDaily.day <= today,
        )
        .group_by(Song.id, Song.title, Song.duration_ms)
        .order_by(func.sum(SongPlayDaily.valid_plays).desc(), Song.id.asc())
        .limit(limit)
    ).all()

    if not rows:
        # Fallback to newest READY releases when no rollup data exists.
        fallback_rows = session.execute(
            select(Song.id.label("song_id"), Song.title, Song.duration_ms)
            .where(Song.status == SongStatus.READY, Song.deleted_at.is_(None))
            .order_by(Song.created_at.desc(), Song.id.asc())
            .limit(limit)
        ).all()
        song_ids = [r.song_id for r in fallback_rows]
        artists_by_song = _load_artist_names(session, song_ids)
        result = TrendingResponse(
            window=window,
            songs=[
                TrendingSongItem(
                    song_id=r.song_id,
                    title=r.title,
                    duration_ms=r.duration_ms,
                    valid_plays=0,
                    artist_names=artists_by_song.get(r.song_id, []),
                )
                for r in fallback_rows
            ],
        )
    else:
        song_ids = [r.song_id for r in rows]
        artists_by_song = _load_artist_names(session, song_ids)
        result = TrendingResponse(
            window=window,
            songs=[
                TrendingSongItem(
                    song_id=r.song_id,
                    title=r.title,
                    duration_ms=r.duration_ms,
                    valid_plays=int(r.valid_plays),
                    artist_names=artists_by_song.get(r.song_id, []),
                )
                for r in rows
            ],
        )

    if redis_client is not None:
        with contextlib.suppress(RedisError):
            redis_client.setex(key, TRENDING_CACHE_TTL_SECONDS, result.model_dump_json())

    return result


def _load_artist_names(session: Session, song_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not song_ids:
        return {}
    rows = session.execute(
        select(SongArtist.song_id, Artist.name)
        .join(Artist, Artist.id == SongArtist.artist_id)
        .where(SongArtist.song_id.in_(song_ids))
        .order_by(SongArtist.position.asc())
    ).all()
    grouped: dict[uuid.UUID, list[str]] = {}
    for row in rows:
        grouped.setdefault(row.song_id, []).append(row.name)
    return grouped
