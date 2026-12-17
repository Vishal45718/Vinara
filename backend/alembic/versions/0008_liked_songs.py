"""Add liked_songs table.

Revision ID: 0008_liked_songs
Revises: 0007_playlists
Create Date: 2026-12-17 20:40:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "liked_songs",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("song_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["song_id"],
            ["songs.id"],
            name=op.f("fk_liked_songs_song_id_songs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_liked_songs_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "song_id", name=op.f("pk_liked_songs")),
    )
    op.create_index(
        "ix_liked_songs_song_id",
        "liked_songs",
        ["song_id"],
        unique=False,
    )
    op.create_index(
        "ix_liked_songs_user_created",
        "liked_songs",
        ["user_id", sa.text("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_liked_songs_user_created", table_name="liked_songs")
    op.drop_index("ix_liked_songs_song_id", table_name="liked_songs")
    op.drop_table("liked_songs")
