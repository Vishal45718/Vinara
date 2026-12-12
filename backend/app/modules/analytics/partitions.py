from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    start = datetime(year, month, 1, tzinfo=UTC)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=UTC)
    else:
        end = datetime(year, month + 1, 1, tzinfo=UTC)
    return start, end


def ensure_playback_events_partition(session: Session, year: int, month: int) -> str:
    """Create the monthly partition for ``playback_events`` if it does not already exist."""
    table_name = f"playback_events_{year:04d}_{month:02d}"
    start, end = month_bounds(year, month)
    session.execute(
        text(
            f"CREATE TABLE IF NOT EXISTS {table_name} "
            f"PARTITION OF playback_events "
            f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
        )
    )
    return table_name
