"""Add followed_artists table.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17 20:42:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "followed_artists",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("artist_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["artist_id"],
            ["artists.id"],
            name=op.f("fk_followed_artists_artist_id_artists"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_followed_artists_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "artist_id", name=op.f("pk_followed_artists")),
    )
    op.create_index(
        "ix_followed_artists_artist_id",
        "followed_artists",
        ["artist_id"],
        unique=False,
    )
    op.create_index(
        "ix_followed_artists_user_created",
        "followed_artists",
        ["user_id", sa.text("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_followed_artists_user_created", table_name="followed_artists")
    op.drop_index("ix_followed_artists_artist_id", table_name="followed_artists")
    op.drop_table("followed_artists")
