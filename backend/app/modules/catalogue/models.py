from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.enums import SongArtistRole, SongStatus
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_check, enum_column

# Deferred to later tasks (they depend on tables that do not exist yet):
#   songs.search_vector (generated tsvector) and search indexes   (T23)


class Song(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "songs"

    album_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("albums.id", ondelete="SET NULL"))
    uploader_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    track_number: Mapped[int | None] = mapped_column(SmallInteger)
    disc_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    explicit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    genre: Mapped[str | None] = mapped_column(String(100))
    language: Mapped[str | None] = mapped_column(String(35))
    release_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[SongStatus] = mapped_column(
        enum_column(SongStatus, 20),
        nullable=False,
        default=SongStatus.UPLOADING,
        server_default="UPLOADING",
    )
    status_reason: Mapped[str | None] = mapped_column(String(500))
    active_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "song_assets.id",
            ondelete="SET NULL",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        nullable=True,
    )
    play_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_vector: Mapped[str | None] = mapped_column(TSVECTOR, nullable=True)

    __table_args__ = (
        CheckConstraint("length(btrim(title)) > 0", name="title_not_blank"),
        CheckConstraint("duration_ms > 0", name="duration_positive"),
        CheckConstraint("track_number > 0", name="track_number_positive"),
        CheckConstraint("disc_number > 0", name="disc_number_positive"),
        CheckConstraint("play_count >= 0", name="play_count_non_negative"),
        enum_check("status", SongStatus, "status_valid"),
        Index("ix_songs_status", "status"),
        Index("ix_songs_album_id", "album_id"),
        Index("ix_songs_uploader_user_id", "uploader_user_id"),
        # One track slot per album/disc among live songs; soft-deleted songs free their slot.
        Index(
            "uq_songs_album_disc_track",
            "album_id",
            "disc_number",
            "track_number",
            unique=True,
            postgresql_where=text(
                "album_id IS NOT NULL AND track_number IS NOT NULL AND deleted_at IS NULL"
            ),
        ),
        # Serves "most played" for trending/fallback queries.
        Index(
            "ix_songs_ready_play_count",
            text("play_count DESC"),
            postgresql_where=text("status = 'READY' AND deleted_at IS NULL"),
        ),
    )


class SongArtist(Base):
    __tablename__ = "song_artists"

    song_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    artist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("artists.id", ondelete="RESTRICT"), primary_key=True
    )
    role: Mapped[SongArtistRole] = mapped_column(enum_column(SongArtistRole, 20), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))

    __table_args__ = (
        CheckConstraint("position >= 0", name="position_non_negative"),
        enum_check("role", SongArtistRole, "role_valid"),
        Index("ix_song_artists_artist_id_song_id", "artist_id", "song_id"),
        # Exactly one primary artist per song (at-least-one is enforced by the service).
        Index(
            "uq_song_artists_one_primary",
            "song_id",
            unique=True,
            postgresql_where=text("role = 'primary'"),
        ),
    )
