"""Worker-side upload probing and validation orchestration (transcoding arrives in T16-T17)."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.enums import SongAssetStatus, SongStatus
from app.modules.catalogue.service import CatalogueService
from app.modules.uploads.probe import AudioProbeResult, AudioValidationError, probe_audio_file
from app.modules.uploads.repository import SongAssetRepository
from app.modules.uploads.state import (
    AssetTransition,
    SongTransition,
    next_asset_status,
    next_song_status,
)
from app.platform.storage.base import ObjectStorage

logger = logging.getLogger(__name__)


def process_uploaded_asset(
    session: Session,
    storage: ObjectStorage,
    asset_id: UUID,
    *,
    prober: Callable[[Path], AudioProbeResult] = probe_audio_file,
) -> dict[str, str]:
    """Download an uploaded asset to a temp dir, probe/validate it, and persist outcome."""
    assets = SongAssetRepository(session)
    catalogue = CatalogueService(session)

    asset = assets.get_by_id(asset_id)
    if asset is None:
        logger.warning("process_uploaded_asset: asset not found asset_id=%s", asset_id)
        return {"asset_id": str(asset_id), "status": "not_found"}

    if asset.status is SongAssetStatus.VALIDATED:
        return {"asset_id": str(asset.id), "status": "already_validated"}
    if asset.status is SongAssetStatus.REJECTED:
        return {"asset_id": str(asset.id), "status": "already_rejected"}
    if asset.status is not SongAssetStatus.UPLOADED:
        logger.warning(
            "process_uploaded_asset: unexpected status=%s asset_id=%s",
            asset.status.value,
            asset.id,
        )
        return {"asset_id": str(asset.id), "status": f"ignored_{asset.status.value.lower()}"}

    song = catalogue.get_song_for_processing(asset.song_id)
    if song is None:
        logger.warning("process_uploaded_asset: song missing/deleted song_id=%s", asset.song_id)
        return {"asset_id": str(asset.id), "status": "song_not_found"}

    with tempfile.TemporaryDirectory(prefix="sonara-probe-") as tmp_dir:
        local_path = Path(tmp_dir) / Path(asset.storage_key).name
        try:
            storage.download_to_path(
                bucket=asset.bucket, key=asset.storage_key, path=str(local_path)
            )
        except NotFoundError:
            return _reject_asset(
                session,
                catalogue,
                asset_id=asset.id,
                song_id=song.id,
                reason="Uploaded audio file could not be found.",
            )

        try:
            probe_result = prober(local_path)
        except AudioValidationError as exc:
            return _reject_asset(
                session,
                catalogue,
                asset_id=asset.id,
                song_id=song.id,
                reason=exc.reason,
            )

    asset.probe = probe_result.raw_probe
    asset.status = next_asset_status(asset.status, AssetTransition.VALIDATE)
    catalogue.set_duration_ms(song, probe_result.duration_ms, commit=False)
    session.commit()
    return {
        "asset_id": str(asset.id),
        "status": "validated",
        "duration_ms": str(probe_result.duration_ms),
    }


def _reject_asset(
    session: Session,
    catalogue: CatalogueService,
    *,
    asset_id: UUID,
    song_id: UUID,
    reason: str,
) -> dict[str, str]:
    asset = SongAssetRepository(session).get_by_id(asset_id)
    song = catalogue.get_song_for_processing(song_id)
    if asset is None or song is None:
        return {"asset_id": str(asset_id), "status": "not_found"}

    asset.status = next_asset_status(asset.status, AssetTransition.REJECT)
    next_song = next_song_status(song.status, SongTransition.PROCESSING_FAILED)
    next_reason = reason if next_song is SongStatus.FAILED else song.status_reason
    catalogue.set_upload_status(song, next_song, status_reason=next_reason, commit=False)
    session.commit()
    return {"asset_id": str(asset.id), "status": "rejected", "reason": reason}
