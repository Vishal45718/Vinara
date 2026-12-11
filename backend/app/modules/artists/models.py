from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.enums import AlbumType
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_check, enum_column


class Artist(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "artists"

    # RESTRICT: a user who owns an artist profile cannot be deleted until the profile is removed
    # or transferred; cascading would silently destroy a catalogue (see context/05).
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    bio: Mapped[str | None] = mapped_column(Text)
    avatar_key: Mapped[str | None] = mapped_column(String(512))
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_format"),
    )


class Album(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "albums"

    artist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("artists.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    album_type: Mapped[AlbumType] = mapped_column(
        enum_column(AlbumType, 20),
        nullable=False,
        default=AlbumType.ALBUM,
        server_default="album",
    )
    release_date: Mapped[date | None] = mapped_column(Date)
    cover_key: Mapped[str | None] = mapped_column(String(512))

    __table_args__ = (
        # NULLS NOT DISTINCT (PostgreSQL 15+): two undated albums with the same title clash too.
        UniqueConstraint(
            "artist_id",
            "title",
            "release_date",
            name="uq_albums_artist_title_release",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("length(btrim(title)) > 0", name="title_not_blank"),
        enum_check("album_type", AlbumType, "album_type_valid"),
        Index("ix_albums_artist_release", "artist_id", text("release_date DESC")),
    )
