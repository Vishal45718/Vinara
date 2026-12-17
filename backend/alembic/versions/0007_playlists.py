"""playlists and playlist_songs

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17 19:50:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "playlists",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("visibility", sa.String(length=20), server_default="private", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_playlists_name_not_blank"),
        sa.CheckConstraint(
            "visibility IN ('private', 'unlisted', 'public')",
            name="ck_playlists_visibility_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name="fk_playlists_owner_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_playlists"),
    )
    op.create_index(
        "ix_playlists_owner_updated",
        "playlists",
        ["owner_user_id", sa.text("updated_at DESC")],
    )
    op.create_table(
        "playlist_songs",
        sa.Column("playlist_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("song_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("added_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("position >= 0", name="ck_playlist_songs_position_non_negative"),
        sa.ForeignKeyConstraint(
            ["added_by"], ["users.id"], name="fk_playlist_songs_added_by_users", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["playlist_id"],
            ["playlists.id"],
            name="fk_playlist_songs_playlist_id_playlists",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["song_id"], ["songs.id"], name="fk_playlist_songs_song_id_songs", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("playlist_id", "song_id", name="pk_playlist_songs"),
        sa.UniqueConstraint(
            "playlist_id",
            "position",
            deferrable=True,
            initially="DEFERRED",
            name="uq_playlist_songs_position",
        ),
    )
    op.create_index("ix_playlist_songs_song_id", "playlist_songs", ["song_id"])


def downgrade() -> None:
    op.drop_index("ix_playlist_songs_song_id", table_name="playlist_songs")
    op.drop_table("playlist_songs")
    op.drop_index("ix_playlists_owner_updated", table_name="playlists")
    op.drop_table("playlists")
