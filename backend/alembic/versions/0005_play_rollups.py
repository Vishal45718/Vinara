"""song_play_daily and artist_play_daily rollup tables

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12 17:25:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "song_play_daily",
        sa.Column(
            "song_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("songs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("valid_plays", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("unique_listeners", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("song_id", "day", name="pk_song_play_daily"),
    )
    op.create_index("ix_song_play_daily_day", "song_play_daily", ["day"])

    op.create_table(
        "artist_play_daily",
        sa.Column(
            "artist_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("artists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("valid_plays", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("artist_id", "day", name="pk_artist_play_daily"),
    )
    op.create_index("ix_artist_play_daily_day", "artist_play_daily", ["day"])


def downgrade() -> None:
    op.drop_index("ix_artist_play_daily_day", table_name="artist_play_daily")
    op.drop_table("artist_play_daily")
    op.drop_index("ix_song_play_daily_day", table_name="song_play_daily")
    op.drop_table("song_play_daily")
