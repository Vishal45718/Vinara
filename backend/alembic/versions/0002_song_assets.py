"""song_assets table and songs.active_asset_id

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12 11:25:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "song_assets",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("song_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("bucket", sa.String(length=63), nullable=False),
        sa.Column("storage_key", sa.String(length=1024), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING_UPLOAD",
                "UPLOADED",
                "VALIDATED",
                "REJECTED",
                name="songassetstatus",
                native_enum=False,
                length=20,
            ),
            server_default="PENDING_UPLOAD",
            nullable=False,
        ),
        sa.Column("probe", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("master_manifest_key", sa.String(length=1024), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_song_assets_size_positive")),
        sa.CheckConstraint(
            "status IN ('PENDING_UPLOAD', 'UPLOADED', 'VALIDATED', 'REJECTED')",
            name=op.f("ck_song_assets_status_valid"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_song_assets_version_positive")),
        sa.ForeignKeyConstraint(
            ["song_id"], ["songs.id"], name=op.f("fk_song_assets_song_id_songs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_song_assets")),
        sa.UniqueConstraint("song_id", "version", name="uq_song_assets_song_version"),
        sa.UniqueConstraint("storage_key", name=op.f("uq_song_assets_storage_key")),
    )
    op.create_index("ix_song_assets_song_id", "song_assets", ["song_id"], unique=False)
    op.create_index(
        "ix_song_assets_status_created", "song_assets", ["status", "created_at"], unique=False
    )

    op.add_column("songs", sa.Column("active_asset_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_songs_active_asset_id_song_assets"),
        "songs",
        "song_assets",
        ["active_asset_id"],
        ["id"],
        ondelete="SET NULL",
        deferrable=True,
        initially="DEFERRED",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_songs_active_asset_id_song_assets"), "songs", type_="foreignkey"
    )
    op.drop_column("songs", "active_asset_id")
    op.drop_index("ix_song_assets_status_created", table_name="song_assets")
    op.drop_index("ix_song_assets_song_id", table_name="song_assets")
    op.drop_table("song_assets")
