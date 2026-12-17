"""Worker-side upload probing, AAC HLS transcoding, upload, and publishing pipeline."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError
from app.db.enums import (
    SongAssetStatus,
    SongStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
)
from app.modules.catalogue.service import CatalogueService
from app.modules.observability.service import time_processing_stage
from app.modules.uploads.manifest import write_master_playlist
from app.modules.uploads.probe import AudioProbeResult, AudioValidationError, probe_audio_file
from app.modules.uploads.publish import (
    mark_asset_rejected,
    publish_asset_renditions,
    upload_hls_artifacts,
)
from app.modules.uploads.repository import SongAssetRepository, SongVariantRepository
from app.modules.uploads.transcode import TranscodedRendition, TranscodeError, transcode_hls_aac
from app.platform.storage.base import ObjectStorage
from app.platform.storage.keys import media_master_manifest_key

logger = logging.getLogger(__name__)


def process_uploaded_asset(
    session: Session,
    storage: ObjectStorage,
    asset_id: UUID,
    *,
    settings: Settings | None = None,
    prober: Callable[[Path], AudioProbeResult] = probe_audio_file,
    transcoder: Callable[[Path, Path, AudioProbeResult], list[TranscodedRendition]] | None = None,
) -> dict[str, str]:
    """Download, probe, transcode to AAC HLS, upload renditions, and publish atomically."""
    effective_settings = settings or get_settings()
    assets = SongAssetRepository(session)
    variant_repo = SongVariantRepository(session)
    catalogue = CatalogueService(session)

    asset = assets.get_by_id(asset_id)
    if asset is None:
        logger.warning("process_uploaded_asset: asset not found asset_id=%s", asset_id)
        return {"asset_id": str(asset_id), "status": "not_found"}

    if asset.status is SongAssetStatus.REJECTED:
        return {"asset_id": str(asset.id), "status": "already_rejected"}

    if asset.status is SongAssetStatus.VALIDATED:
        existing_variants = variant_repo.list_for_asset(asset.id)
        if (
            asset.master_manifest_key is not None
            and existing_variants
            and all(variant.status is SongVariantStatus.READY for variant in existing_variants)
        ):
            return {"asset_id": str(asset.id), "status": "already_ready"}
        return {"asset_id": str(asset.id), "status": "already_validated"}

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

    if song.status is SongStatus.FAILED:
        return {"asset_id": str(asset.id), "status": "already_failed"}
    if song.status not in {SongStatus.PROCESSING, SongStatus.READY}:
        return {"asset_id": str(asset.id), "status": f"ignored_song_{song.status.value.lower()}"}

    def _default_transcode(
        src: Path, out_root: Path, probe: AudioProbeResult
    ) -> list[TranscodedRendition]:
        return transcode_hls_aac(
            src,
            out_root,
            probe,
            configured_bitrates=effective_settings.transcode_aac_bitrates_kbps,
            timeout_seconds=effective_settings.transcode_timeout_seconds,
        )

    run_transcode = transcoder or _default_transcode
    master_key = media_master_manifest_key(asset.song_id, asset.version, SongVariantCodec.AAC.value)

    with tempfile.TemporaryDirectory(prefix="sonara-process-") as tmp_dir:
        work_dir = Path(tmp_dir)
        local_path = work_dir / Path(asset.storage_key).name
        hls_dir = work_dir / "hls"
        hls_dir.mkdir(parents=True, exist_ok=True)

        try:
            storage.download_to_path(
                bucket=asset.bucket, key=asset.storage_key, path=str(local_path)
            )
        except NotFoundError:
            return mark_asset_rejected(
                session,
                asset_id=asset.id,
                reason="Uploaded audio file could not be found.",
            )

        try:
            with time_processing_stage("probe"):
                probe_result = prober(local_path)
        except AudioValidationError as exc:
            return mark_asset_rejected(
                session,
                asset_id=asset.id,
                reason=exc.reason,
            )

        try:
            with time_processing_stage("transcode"):
                renditions = run_transcode(local_path, hls_dir, probe_result)
        except TranscodeError as exc:
            failed_variant = (
                (
                    SongVariantCodec.AAC,
                    exc.bitrate_kbps,
                    SongVariantContainer.HLS_FMP4,
                    effective_settings.s3_bucket_media,
                )
                if exc.bitrate_kbps is not None
                else None
            )
            return mark_asset_rejected(
                session,
                asset_id=asset.id,
                reason=exc.reason,
                probe=probe_result.raw_probe,
                failed_variant=failed_variant,
            )

        with time_processing_stage("package"):
            master_path = write_master_playlist(hls_dir, renditions)
        with time_processing_stage("upload"):
            uploaded_variants = upload_hls_artifacts(
                storage,
                bucket=effective_settings.s3_bucket_media,
                song_id=asset.song_id,
                version=asset.version,
                renditions=renditions,
                master_playlist_path=master_path,
                codec=SongVariantCodec.AAC,
            )

    return publish_asset_renditions(
        session,
        asset_id=asset.id,
        master_manifest_key=master_key,
        probe=probe_result,
        variants=uploaded_variants,
        commit=True,
    )
