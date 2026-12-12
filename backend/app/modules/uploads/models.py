from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.enums import (
    SongAssetStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
)
from app.db.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_check, enum_column


class SongAsset(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "song_assets"

    song_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    bucket: Mapped[str] = mapped_column(String(63), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[SongAssetStatus] = mapped_column(
        enum_column(SongAssetStatus, 20),
        nullable=False,
        default=SongAssetStatus.PENDING_UPLOAD,
        server_default="PENDING_UPLOAD",
    )
    probe: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    master_manifest_key: Mapped[str | None] = mapped_column(String(1024))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("song_id", "version", name="uq_song_assets_song_version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        enum_check("status", SongAssetStatus, "status_valid"),
        Index("ix_song_assets_song_id", "song_id"),
        Index("ix_song_assets_status_created", "status", "created_at"),
    )


class SongVariant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "song_variants"

    song_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), nullable=False
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("song_assets.id", ondelete="CASCADE"), nullable=False
    )
    codec: Mapped[SongVariantCodec] = mapped_column(
        enum_column(SongVariantCodec, 20), nullable=False
    )
    bitrate_kbps: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    container: Mapped[SongVariantContainer] = mapped_column(
        enum_column(SongVariantContainer, 20), nullable=False
    )
    bucket: Mapped[str] = mapped_column(String(63), nullable=False)
    playlist_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    segment_prefix: Mapped[str] = mapped_column(String(1024), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    segment_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[SongVariantStatus] = mapped_column(
        enum_column(SongVariantStatus, 20),
        nullable=False,
        default=SongVariantStatus.PENDING,
        server_default="PENDING",
    )
    error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint(
            "asset_id", "codec", "bitrate_kbps", "container", name="uq_song_variants_asset_variant"
        ),
        CheckConstraint("bitrate_kbps > 0", name="bitrate_positive"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("duration_ms > 0", name="duration_positive"),
        CheckConstraint("segment_count > 0", name="segment_count_positive"),
        enum_check("codec", SongVariantCodec, "codec_valid"),
        enum_check("container", SongVariantContainer, "container_valid"),
        enum_check("status", SongVariantStatus, "status_valid"),
        Index("ix_song_variants_song_id", "song_id"),
    )
