from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.enums import PlaybackEventType


class PlaybackEvent(Base):
    """Partitioned playback telemetry event (monthly range on ``received_at``)."""

    __tablename__ = "playback_events"
    __table_args__ = (
        PrimaryKeyConstraint("id", "received_at", name="pk_playback_events"),
        UniqueConstraint(
            "user_id", "client_event_id", "received_at", name="uq_playback_events_user_client_event"
        ),
        CheckConstraint("played_ms >= 0", name="ck_playback_events_played_ms_nonneg"),
        CheckConstraint("position_ms >= 0", name="ck_playback_events_position_ms_nonneg"),
        Index("ix_playback_events_song_received", "song_id", "received_at"),
        Index("ix_playback_events_user_received", "user_id", "received_at"),
        {"postgresql_partition_by": "RANGE (received_at)"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), nullable=False)
    client_event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    song_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    asset_version: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[PlaybackEventType] = mapped_column(
        SAEnum(PlaybackEventType, name="playback_event_type", native_enum=False),
        nullable=False,
    )
    position_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    played_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    bitrate_kbps: Mapped[int] = mapped_column(Integer, nullable=False)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    user_agent_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        server_default=text("NULL"),
    )


class SongPlayDaily(Base):
    """Daily aggregated valid plays (>= 30s) per song."""

    __tablename__ = "song_play_daily"
    __table_args__ = (
        PrimaryKeyConstraint("song_id", "day", name="pk_song_play_daily"),
        Index("ix_song_play_daily_day", "day"),
    )

    song_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("songs.id", ondelete="CASCADE"),
        nullable=False,
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)
    valid_plays: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    unique_listeners: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )


class ArtistPlayDaily(Base):
    """Daily aggregated valid plays (>= 30s) per artist."""

    __tablename__ = "artist_play_daily"
    __table_args__ = (
        PrimaryKeyConstraint("artist_id", "day", name="pk_artist_play_daily"),
        Index("ix_artist_play_daily_day", "day"),
    )

    artist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("artists.id", ondelete="CASCADE"),
        nullable=False,
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)
    valid_plays: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
