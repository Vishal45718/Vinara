"""Database queries for song upload assets and generated renditions."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import (
    SongAssetStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
)
from app.modules.uploads.models import SongAsset, SongVariant


class SongAssetRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, asset_id: UUID) -> SongAsset | None:
        return self._session.get(SongAsset, asset_id)

    def get_by_id_for_update(self, asset_id: UUID) -> SongAsset | None:
        stmt = select(SongAsset).where(SongAsset.id == asset_id).with_for_update()
        return self._session.scalars(stmt).first()

    def get_by_id_for_song_for_update(self, asset_id: UUID, song_id: UUID) -> SongAsset | None:
        stmt = (
            select(SongAsset)
            .where(SongAsset.id == asset_id, SongAsset.song_id == song_id)
            .with_for_update()
        )
        return self._session.scalars(stmt).first()

    def get_latest_for_song_for_update(self, song_id: UUID) -> SongAsset | None:
        stmt = (
            select(SongAsset)
            .where(SongAsset.song_id == song_id)
            .order_by(SongAsset.version.desc())
            .limit(1)
            .with_for_update()
        )
        return self._session.scalars(stmt).first()

    def get_max_version(self, song_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(SongAsset.version), 0)).where(
            SongAsset.song_id == song_id
        )
        return int(self._session.scalar(stmt) or 0)

    def count_for_song(self, song_id: UUID) -> int:
        stmt = select(func.count()).select_from(SongAsset).where(SongAsset.song_id == song_id)
        return int(self._session.scalar(stmt) or 0)

    def list_abandoned_pending_for_update(
        self, cutoff: datetime, *, limit: int = 100
    ) -> list[SongAsset]:
        """Lock up to `limit` uncompleted uploads older than `cutoff` (skip locked)."""
        stmt = (
            select(SongAsset)
            .where(
                SongAsset.status == SongAssetStatus.PENDING_UPLOAD,
                SongAsset.created_at < cutoff,
            )
            .order_by(SongAsset.created_at.asc(), SongAsset.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(self._session.scalars(stmt).all())

    def add(self, asset: SongAsset) -> SongAsset:
        self._session.add(asset)
        self._session.flush()
        return asset

    def delete(self, asset: SongAsset) -> None:
        self._session.delete(asset)
        self._session.flush()


class SongVariantRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_asset(self, asset_id: UUID) -> list[SongVariant]:
        stmt = (
            select(SongVariant)
            .where(SongVariant.asset_id == asset_id)
            .order_by(SongVariant.bitrate_kbps.asc(), SongVariant.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    def list_for_song(self, song_id: UUID) -> list[SongVariant]:
        stmt = (
            select(SongVariant)
            .where(SongVariant.song_id == song_id)
            .order_by(SongVariant.bitrate_kbps.asc(), SongVariant.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    def get_by_spec(
        self,
        asset_id: UUID,
        *,
        codec: SongVariantCodec,
        bitrate_kbps: int,
        container: SongVariantContainer,
    ) -> SongVariant | None:
        stmt = select(SongVariant).where(
            SongVariant.asset_id == asset_id,
            SongVariant.codec == codec,
            SongVariant.bitrate_kbps == bitrate_kbps,
            SongVariant.container == container,
        )
        return self._session.scalars(stmt).first()

    def upsert_ready(
        self,
        *,
        song_id: UUID,
        asset_id: UUID,
        codec: SongVariantCodec,
        bitrate_kbps: int,
        container: SongVariantContainer,
        bucket: str,
        playlist_key: str,
        segment_prefix: str,
        size_bytes: int,
        duration_ms: int,
        segment_count: int,
    ) -> SongVariant:
        existing = self.get_by_spec(
            asset_id, codec=codec, bitrate_kbps=bitrate_kbps, container=container
        )
        if existing is None:
            variant = SongVariant(
                song_id=song_id,
                asset_id=asset_id,
                codec=codec,
                bitrate_kbps=bitrate_kbps,
                container=container,
                bucket=bucket,
                playlist_key=playlist_key,
                segment_prefix=segment_prefix,
                size_bytes=size_bytes,
                duration_ms=duration_ms,
                segment_count=segment_count,
                status=SongVariantStatus.READY,
                error=None,
            )
            self._session.add(variant)
            self._session.flush()
            return variant

        existing.bucket = bucket
        existing.playlist_key = playlist_key
        existing.segment_prefix = segment_prefix
        existing.size_bytes = size_bytes
        existing.duration_ms = duration_ms
        existing.segment_count = segment_count
        existing.status = SongVariantStatus.READY
        existing.error = None
        self._session.flush()
        return existing

    def upsert_failed(
        self,
        *,
        song_id: UUID,
        asset_id: UUID,
        codec: SongVariantCodec,
        bitrate_kbps: int,
        container: SongVariantContainer,
        bucket: str,
        playlist_key: str,
        segment_prefix: str,
        error: str,
    ) -> SongVariant:
        existing = self.get_by_spec(
            asset_id, codec=codec, bitrate_kbps=bitrate_kbps, container=container
        )
        if existing is None:
            variant = SongVariant(
                song_id=song_id,
                asset_id=asset_id,
                codec=codec,
                bitrate_kbps=bitrate_kbps,
                container=container,
                bucket=bucket,
                playlist_key=playlist_key,
                segment_prefix=segment_prefix,
                size_bytes=None,
                duration_ms=None,
                segment_count=None,
                status=SongVariantStatus.FAILED,
                error=error,
            )
            self._session.add(variant)
            self._session.flush()
            return variant

        existing.bucket = bucket
        existing.playlist_key = playlist_key
        existing.segment_prefix = segment_prefix
        existing.size_bytes = None
        existing.duration_ms = None
        existing.segment_count = None
        existing.status = SongVariantStatus.FAILED
        existing.error = error
        self._session.flush()
        return existing
