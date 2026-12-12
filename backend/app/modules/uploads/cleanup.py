"""Periodic cleanup of abandoned PENDING_UPLOAD upload sessions (> 24 h)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.catalogue.service import CatalogueService
from app.modules.uploads.repository import SongAssetRepository
from app.platform.storage.base import ObjectStorage

logger = logging.getLogger(__name__)

DEFAULT_ABANDONED_TTL_HOURS = 24
DEFAULT_CLEANUP_BATCH_SIZE = 100


@dataclass(frozen=True)
class CleanupResult:
    inspected_assets: int
    deleted_assets: int
    deleted_songs: int
    deleted_objects: int


def cleanup_abandoned_uploads(
    session: Session,
    storage: ObjectStorage,
    *,
    max_age_hours: int = DEFAULT_ABANDONED_TTL_HOURS,
    batch_size: int = DEFAULT_CLEANUP_BATCH_SIZE,
    now: datetime | None = None,
) -> CleanupResult:
    """Remove abandoned `PENDING_UPLOAD` assets older than `max_age_hours` (and empty drafts).

    Completed assets (`UPLOADED`, `VALIDATED`, `REJECTED`) and `READY` songs are untouched:
    when a re-upload version (`v2`) is abandoned on a `READY` song, only `v2` is removed.
    """
    if max_age_hours < 1:
        raise ValueError("max_age_hours must be >= 1.")
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1.")

    reference_time = now or datetime.now(UTC)
    cutoff = reference_time - timedelta(hours=max_age_hours)

    assets = SongAssetRepository(session)
    catalogue = CatalogueService(session)

    abandoned = assets.list_abandoned_pending_for_update(cutoff, limit=batch_size)
    if not abandoned:
        return CleanupResult(
            inspected_assets=0, deleted_assets=0, deleted_songs=0, deleted_objects=0
        )

    deleted_assets = 0
    deleted_objects = 0
    touched_song_ids: set[UUID] = set()

    for asset in abandoned:
        if storage.head(bucket=asset.bucket, key=asset.storage_key) is not None:
            storage.delete(bucket=asset.bucket, key=asset.storage_key)
            deleted_objects += 1
        touched_song_ids.add(asset.song_id)
        assets.delete(asset)
        deleted_assets += 1

    deleted_songs = 0
    for song_id in sorted(touched_song_ids, key=str):
        if assets.count_for_song(song_id) == 0 and catalogue.delete_abandoned_draft(
            song_id, commit=False
        ):
            deleted_songs += 1

    session.commit()
    logger.info(
        "cleanup_abandoned_uploads completed cutoff=%s "
        "deleted_assets=%s deleted_songs=%s deleted_objects=%s",
        cutoff.isoformat(),
        deleted_assets,
        deleted_songs,
        deleted_objects,
    )
    return CleanupResult(
        inspected_assets=len(abandoned),
        deleted_assets=deleted_assets,
        deleted_songs=deleted_songs,
        deleted_objects=deleted_objects,
    )
