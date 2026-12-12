from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import distinct, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.modules.analytics.models import ArtistPlayDaily, PlaybackEvent, SongPlayDaily
from app.modules.catalogue.models import Song, SongArtist

VALID_PLAY_MIN_MS = 30_000


@dataclass(frozen=True)
class RollupSummary:
    day: date
    songs_updated: int
    artists_updated: int


def run_daily_rollup(
    session: Session,
    target_day: date,
    *,
    min_played_ms: int = VALID_PLAY_MIN_MS,
) -> RollupSummary:
    """Idempotently aggregate valid plays (>= 30s) for ``target_day`` (UTC)."""
    day_start = datetime(target_day.year, target_day.month, target_day.day, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)

    song_rows = session.execute(
        select(
            PlaybackEvent.song_id,
            func.count().label("valid_plays"),
            func.count(distinct(PlaybackEvent.user_id)).label("unique_listeners"),
        )
        .join(Song, Song.id == PlaybackEvent.song_id)
        .where(
            PlaybackEvent.received_at >= day_start,
            PlaybackEvent.received_at < day_end,
            PlaybackEvent.played_ms >= min_played_ms,
        )
        .group_by(PlaybackEvent.song_id)
    ).all()

    if not song_rows:
        return RollupSummary(day=target_day, songs_updated=0, artists_updated=0)

    song_values = [
        {
            "song_id": row.song_id,
            "day": target_day,
            "valid_plays": int(row.valid_plays),
            "unique_listeners": int(row.unique_listeners),
        }
        for row in song_rows
    ]
    song_stmt = pg_insert(SongPlayDaily).values(song_values)
    song_stmt = song_stmt.on_conflict_do_update(
        constraint="pk_song_play_daily",
        set_={
            "valid_plays": song_stmt.excluded.valid_plays,
            "unique_listeners": song_stmt.excluded.unique_listeners,
        },
    )
    session.execute(song_stmt)

    affected_song_ids = [row.song_id for row in song_rows]

    # Recompute total play_count from song_play_daily for affected songs (idempotent).
    totals = session.execute(
        select(
            SongPlayDaily.song_id,
            func.coalesce(func.sum(SongPlayDaily.valid_plays), 0).label("total_plays"),
        )
        .where(SongPlayDaily.song_id.in_(affected_song_ids))
        .group_by(SongPlayDaily.song_id)
    ).all()
    for total_row in totals:
        session.execute(
            update(Song)
            .where(Song.id == total_row.song_id)
            .values(play_count=int(total_row.total_plays))
        )

    artist_rows = session.execute(
        select(
            SongArtist.artist_id,
            func.coalesce(func.sum(SongPlayDaily.valid_plays), 0).label("valid_plays"),
        )
        .join(SongPlayDaily, SongPlayDaily.song_id == SongArtist.song_id)
        .where(SongPlayDaily.day == target_day)
        .group_by(SongArtist.artist_id)
    ).all()

    if artist_rows:
        artist_values = [
            {
                "artist_id": row.artist_id,
                "day": target_day,
                "valid_plays": int(row.valid_plays),
            }
            for row in artist_rows
        ]
        artist_stmt = pg_insert(ArtistPlayDaily).values(artist_values)
        artist_stmt = artist_stmt.on_conflict_do_update(
            constraint="pk_artist_play_daily",
            set_={"valid_plays": artist_stmt.excluded.valid_plays},
        )
        session.execute(artist_stmt)

    return RollupSummary(
        day=target_day,
        songs_updated=len(song_rows),
        artists_updated=len(artist_rows),
    )
