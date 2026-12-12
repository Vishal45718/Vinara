"""playback_events partitioned table

Revision ID: 0004_playback_events
Revises: 0003_song_variants
Create Date: 2026-12-12 16:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "playback_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("client_event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("song_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_version", sa.Integer(), nullable=False),
        sa.Column(
            "event_type",
            sa.Enum("start", "complete", "skip", "stop", name="playback_event_type", native_enum=False),
            nullable=False,
        ),
        sa.Column("position_ms", sa.Integer(), nullable=False),
        sa.Column("played_ms", sa.Integer(), nullable=False),
        sa.Column("bitrate_kbps", sa.Integer(), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_agent_hash", sa.String(length=64), server_default=sa.text("NULL"), nullable=True),
        sa.CheckConstraint("played_ms >= 0", name="ck_playback_events_played_ms_nonneg"),
        sa.CheckConstraint("position_ms >= 0", name="ck_playback_events_position_ms_nonneg"),
        sa.PrimaryKeyConstraint("id", "received_at", name="pk_playback_events"),
        sa.UniqueConstraint("user_id", "client_event_id", "received_at", name="uq_playback_events_user_client_event"),
        postgresql_partition_by="RANGE (received_at)",
    )
    op.create_index("ix_playback_events_song_received", "playback_events", ["song_id", "received_at"])
    op.create_index("ix_playback_events_user_received", "playback_events", ["user_id", "received_at"])

    # Default partition ensures inserts never fail if a future monthly partition hasn't been created yet.
    op.execute("CREATE TABLE playback_events_default PARTITION OF playback_events DEFAULT")
    op.execute(
        "CREATE TABLE playback_events_2026_12 PARTITION OF playback_events "
        "FOR VALUES FROM ('2026-12-01T00:00:00Z') TO ('2027-01-01T00:00:00Z')"
    )


def downgrade() -> None:
    op.drop_table("playback_events_2026_12")
    op.drop_table("playback_events_default")
    op.drop_index("ix_playback_events_user_received", table_name="playback_events")
    op.drop_index("ix_playback_events_song_received", table_name="playback_events")
    op.drop_table("playback_events")
