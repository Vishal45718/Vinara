"""song_variants table

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12 13:10:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "song_variants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("song_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column(
            "codec",
            sa.Enum("aac", "opus", name="songvariantcodec", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("bitrate_kbps", sa.SmallInteger(), nullable=False),
        sa.Column(
            "container",
            sa.Enum(
                "hls_fmp4",
                "ogg",
                "webm",
                name="songvariantcontainer",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("bucket", sa.String(length=63), nullable=False),
        sa.Column("playlist_key", sa.String(length=1024), nullable=False),
        sa.Column("segment_prefix", sa.String(length=1024), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("segment_count", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING",
                "READY",
                "FAILED",
                name="songvariantstatus",
                native_enum=False,
                length=20,
            ),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("bitrate_kbps > 0", name=op.f("ck_song_variants_bitrate_positive")),
        sa.CheckConstraint("duration_ms > 0", name=op.f("ck_song_variants_duration_positive")),
        sa.CheckConstraint(
            "segment_count > 0", name=op.f("ck_song_variants_segment_count_positive")
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_song_variants_size_positive")),
        sa.CheckConstraint("codec IN ('aac', 'opus')", name=op.f("ck_song_variants_codec_valid")),
        sa.CheckConstraint(
            "container IN ('hls_fmp4', 'ogg', 'webm')",
            name=op.f("ck_song_variants_container_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'READY', 'FAILED')",
            name=op.f("ck_song_variants_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"],
            ["song_assets.id"],
            name=op.f("fk_song_variants_asset_id_song_assets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["song_id"], ["songs.id"], name=op.f("fk_song_variants_song_id_songs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_song_variants")),
        sa.UniqueConstraint(
            "asset_id",
            "codec",
            "bitrate_kbps",
            "container",
            name="uq_song_variants_asset_variant",
        ),
    )
    op.create_index("ix_song_variants_song_id", "song_variants", ["song_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_song_variants_song_id", table_name="song_variants")
    op.drop_table("song_variants")
