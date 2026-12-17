"""Upload generated HLS media artifacts and publish song renditions atomically."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.enums import (
    SongAssetStatus,
    SongStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
)
from app.modules.catalogue.service import CatalogueService
from app.modules.observability.service import record_processing_job, record_upload
from app.modules.uploads.manifest import (
    FMP4_MEDIA_CONTENT_TYPE,
    IMMUTABLE_MEDIA_CACHE_CONTROL,
    PLAYLIST_CACHE_CONTROL,
    PLAYLIST_CONTENT_TYPE,
)
from app.modules.uploads.probe import AudioProbeResult
from app.modules.uploads.repository import SongAssetRepository, SongVariantRepository
from app.modules.uploads.state import (
    AssetTransition,
    SongTransition,
    next_asset_status,
    next_song_status,
)
from app.modules.uploads.transcode import TranscodedRendition
from app.platform.storage.base import ObjectStorage
from app.platform.storage.keys import (
    media_master_manifest_key,
    media_variant_object_key,
    media_variant_playlist_key,
    media_variant_prefix,
)

STATUS_REASON_MAX_LENGTH = 500


@dataclass(frozen=True)
class UploadedVariantSpec:
    codec: SongVariantCodec
    bitrate_kbps: int
    container: SongVariantContainer
    bucket: str
    playlist_key: str
    segment_prefix: str
    size_bytes: int
    duration_ms: int
    segment_count: int


def upload_hls_artifacts(
    storage: ObjectStorage,
    *,
    bucket: str,
    song_id: UUID,
    version: int,
    renditions: Sequence[TranscodedRendition],
    master_playlist_path: Path,
    codec: SongVariantCodec = SongVariantCodec.AAC,
) -> list[UploadedVariantSpec]:
    """Upload HLS variant files first (immutable segments, short-cache playlists), then master."""
    if not renditions:
        raise ValueError("At least one rendition is required to upload HLS artifacts.")

    specs: list[UploadedVariantSpec] = []
    for rendition in sorted(renditions, key=lambda item: item.bitrate_kbps):
        variant_codec = SongVariantCodec(rendition.codec)
        variant_container = SongVariantContainer(rendition.container)
        prefix = media_variant_prefix(song_id, version, rendition.bitrate_kbps, variant_codec.value)
        playlist_key = media_variant_playlist_key(
            song_id, version, rendition.bitrate_kbps, variant_codec.value
        )

        init_key = media_variant_object_key(
            song_id,
            version,
            rendition.bitrate_kbps,
            rendition.init_path.name,
            variant_codec.value,
        )
        storage.upload_from_path(
            bucket=bucket,
            key=init_key,
            path=str(rendition.init_path),
            content_type=FMP4_MEDIA_CONTENT_TYPE,
            cache_control=IMMUTABLE_MEDIA_CACHE_CONTROL,
        )

        for seg_path in rendition.segment_paths:
            seg_key = media_variant_object_key(
                song_id,
                version,
                rendition.bitrate_kbps,
                seg_path.name,
                variant_codec.value,
            )
            storage.upload_from_path(
                bucket=bucket,
                key=seg_key,
                path=str(seg_path),
                content_type=FMP4_MEDIA_CONTENT_TYPE,
                cache_control=IMMUTABLE_MEDIA_CACHE_CONTROL,
            )

        storage.upload_from_path(
            bucket=bucket,
            key=playlist_key,
            path=str(rendition.playlist_path),
            content_type=PLAYLIST_CONTENT_TYPE,
            cache_control=PLAYLIST_CACHE_CONTROL,
        )

        specs.append(
            UploadedVariantSpec(
                codec=variant_codec,
                bitrate_kbps=rendition.bitrate_kbps,
                container=variant_container,
                bucket=bucket,
                playlist_key=playlist_key,
                segment_prefix=prefix,
                size_bytes=rendition.size_bytes,
                duration_ms=rendition.duration_ms,
                segment_count=rendition.segment_count,
            )
        )

    master_key = media_master_manifest_key(song_id, version, codec.value)
    storage.upload_from_path(
        bucket=bucket,
        key=master_key,
        path=str(master_playlist_path),
        content_type=PLAYLIST_CONTENT_TYPE,
        cache_control=PLAYLIST_CACHE_CONTROL,
    )
    return specs


def publish_asset_renditions(
    session: Session,
    *,
    asset_id: UUID,
    master_manifest_key: str,
    probe: AudioProbeResult,
    variants: Sequence[UploadedVariantSpec],
    commit: bool = True,
) -> dict[str, str]:
    """Persist READY `song_variants`, validate the asset, and publish `songs` in one transaction."""
    assets = SongAssetRepository(session)
    variant_repo = SongVariantRepository(session)
    catalogue = CatalogueService(session)

    asset = assets.get_by_id_for_update(asset_id)
    if asset is None:
        return {"asset_id": str(asset_id), "status": "not_found"}

    song = catalogue.get_song_for_processing(asset.song_id, for_update=True)
    if song is None:
        return {"asset_id": str(asset.id), "status": "song_not_found"}

    existing_variants = variant_repo.list_for_asset(asset.id)
    expected_specs = {(v.codec, v.bitrate_kbps, v.container) for v in variants}
    ready_existing = {
        (v.codec, v.bitrate_kbps, v.container)
        for v in existing_variants
        if v.status is SongVariantStatus.READY
    }
    current_active = (
        assets.get_by_id(song.active_asset_id) if song.active_asset_id is not None else None
    )
    already_activated_or_superseded = song.active_asset_id == asset.id or (
        current_active is not None and current_active.version > asset.version
    )
    if (
        asset.status is SongAssetStatus.VALIDATED
        and asset.master_manifest_key == master_manifest_key
        and expected_specs <= ready_existing
        and len(ready_existing) == len(expected_specs)
        and song.status is SongStatus.READY
        and already_activated_or_superseded
    ):
        return {"asset_id": str(asset.id), "status": "already_ready"}

    if asset.status is not SongAssetStatus.VALIDATED:
        asset.status = next_asset_status(asset.status, AssetTransition.VALIDATE)

    asset.probe = probe.raw_probe
    asset.master_manifest_key = master_manifest_key

    for spec in variants:
        variant_repo.upsert_ready(
            song_id=song.id,
            asset_id=asset.id,
            codec=spec.codec,
            bitrate_kbps=spec.bitrate_kbps,
            container=spec.container,
            bucket=spec.bucket,
            playlist_key=spec.playlist_key,
            segment_prefix=spec.segment_prefix,
            size_bytes=spec.size_bytes,
            duration_ms=spec.duration_ms,
            segment_count=spec.segment_count,
        )

    next_song_status(song.status, SongTransition.PROCESSING_SUCCEEDED)
    should_activate = current_active is None or asset.version >= current_active.version
    catalogue.publish_ready_song(
        song,
        active_asset_id=asset.id,
        duration_ms=probe.duration_ms,
        set_active=should_activate,
        commit=False,
    )

    if commit:
        session.commit()

    record_processing_job("ready")
    return {
        "asset_id": str(asset.id),
        "status": "ready",
        "master_manifest_key": master_manifest_key,
        "duration_ms": str(probe.duration_ms),
        "variant_count": str(len(variants)),
    }


def mark_asset_rejected(
    session: Session,
    *,
    asset_id: UUID,
    reason: str,
    probe: dict[str, Any] | None = None,
    failed_variant: tuple[SongVariantCodec, int, SongVariantContainer, str] | None = None,
    commit: bool = True,
) -> dict[str, str]:
    """Persist permanent rejection without disturbing an existing READY song version."""
    assets = SongAssetRepository(session)
    variant_repo = SongVariantRepository(session)
    catalogue = CatalogueService(session)

    asset = assets.get_by_id_for_update(asset_id)
    if asset is None:
        return {"asset_id": str(asset_id), "status": "not_found"}

    song = catalogue.get_song_for_processing(asset.song_id, for_update=True)
    if song is None:
        return {"asset_id": str(asset.id), "status": "song_not_found"}

    safe_reason = _truncate_reason(reason)
    if probe is not None:
        asset.probe = probe

    if asset.status is SongAssetStatus.UPLOADED:
        asset.status = next_asset_status(asset.status, AssetTransition.REJECT)

    if failed_variant is not None:
        codec, bitrate_kbps, container, media_bucket = failed_variant
        variant_repo.upsert_failed(
            song_id=song.id,
            asset_id=asset.id,
            codec=codec,
            bitrate_kbps=bitrate_kbps,
            container=container,
            bucket=media_bucket,
            playlist_key=media_variant_playlist_key(
                song.id, asset.version, bitrate_kbps, codec.value
            ),
            segment_prefix=media_variant_prefix(song.id, asset.version, bitrate_kbps, codec.value),
            error=safe_reason,
        )

    if song.status in {SongStatus.PROCESSING, SongStatus.READY}:
        next_song = next_song_status(song.status, SongTransition.PROCESSING_FAILED)
        next_reason = safe_reason if next_song is SongStatus.FAILED else song.status_reason
        catalogue.set_upload_status(song, next_song, status_reason=next_reason, commit=False)

    if commit:
        session.commit()
    record_upload("rejected")
    record_processing_job("failed")
    return {"asset_id": str(asset.id), "status": "rejected", "reason": safe_reason}


def mark_asset_processing_failed(
    session: Session,
    *,
    asset_id: UUID,
    reason: str,
    commit: bool = True,
) -> dict[str, str]:
    """Mark a processing song FAILED when transient Celery retries exhaust or time out."""
    assets = SongAssetRepository(session)
    catalogue = CatalogueService(session)

    asset = assets.get_by_id_for_update(asset_id)
    if asset is None:
        return {"asset_id": str(asset_id), "status": "not_found"}
    if asset.status is not SongAssetStatus.UPLOADED:
        return {"asset_id": str(asset.id), "status": f"ignored_{asset.status.value.lower()}"}

    song = catalogue.get_song_for_processing(asset.song_id, for_update=True)
    if song is None:
        return {"asset_id": str(asset.id), "status": "song_not_found"}

    safe_reason = _truncate_reason(reason)
    if song.status is SongStatus.PROCESSING:
        next_song = next_song_status(song.status, SongTransition.PROCESSING_FAILED)
        catalogue.set_upload_status(song, next_song, status_reason=safe_reason, commit=False)

    if commit:
        session.commit()
    record_processing_job("failed")
    return {"asset_id": str(asset.id), "status": "failed", "reason": safe_reason}


def _truncate_reason(reason: str) -> str:
    cleaned = reason.strip()
    if len(cleaned) <= STATUS_REASON_MAX_LENGTH:
        return cleaned
    return cleaned[: STATUS_REASON_MAX_LENGTH - 3] + "..."
