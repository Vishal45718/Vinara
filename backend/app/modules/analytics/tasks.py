from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from celery import shared_task

from app.modules.analytics.rollups import run_daily_rollup
from app.worker.celery_app import SonaraTask, task_session


@shared_task(base=SonaraTask, name="analytics.run_daily_rollups", bind=True)  # type: ignore[misc]
def run_daily_rollups_task(
    self: SonaraTask, target_day_iso: str | None = None
) -> dict[str, object]:
    """Nightly Celery task aggregating valid plays for ``target_day_iso``."""
    target_day = (
        date.fromisoformat(target_day_iso)
        if target_day_iso
        else (datetime.now(UTC) - timedelta(days=1)).date()
    )
    with task_session() as session:
        summary = run_daily_rollup(session, target_day)
        session.commit()
    return {
        "day": summary.day.isoformat(),
        "songs_updated": summary.songs_updated,
        "artists_updated": summary.artists_updated,
    }
