"""Playlist persistence models."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.enums import PlaylistVisibility
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_check, enum_column


class Playlist(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "playlists"

    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    visibility: Mapped[PlaylistVisibility] = mapped_column(
        enum_column(PlaylistVisibility, 20),
        nullable=False,
        default=PlaylistVisibility.PRIVATE,
        server_default=PlaylistVisibility.PRIVATE.value,
    )

    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
        enum_check("visibility", PlaylistVisibility, "visibility_valid"),
        Index("ix_playlists_owner_updated", "owner_user_id", text("updated_at DESC")),
    )


class PlaylistSong(Base):
    __tablename__ = "playlist_songs"

    playlist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("playlists.id", ondelete="CASCADE"), primary_key=True
    )
    song_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    __table_args__ = (
        CheckConstraint("position >= 0", name="position_non_negative"),
        UniqueConstraint(
            "playlist_id",
            "position",
            name="uq_playlist_songs_position",
            deferrable=True,
            initially="DEFERRED",
        ),
        Index("ix_playlist_songs_song_id", "song_id"),
    )
