"""Database queries for song upload assets."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.uploads.models import SongAsset


class SongAssetRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, asset_id: UUID) -> SongAsset | None:
        return self._session.get(SongAsset, asset_id)

    def get_by_id_for_song_for_update(self, asset_id: UUID, song_id: UUID) -> SongAsset | None:
        stmt = (
            select(SongAsset)
            .where(SongAsset.id == asset_id, SongAsset.song_id == song_id)
            .with_for_update()
        )
        return self._session.scalars(stmt).first()

    def get_max_version(self, song_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(SongAsset.version), 0)).where(
            SongAsset.song_id == song_id
        )
        return int(self._session.scalar(stmt) or 0)

    def add(self, asset: SongAsset) -> SongAsset:
        self._session.add(asset)
        self._session.flush()
        return asset
