"""search_vector and pg_trgm indexes

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12 17:30:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.add_column("songs", sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True))
    op.create_index(
        "ix_songs_search_vector",
        "songs",
        ["search_vector"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_artists_name_trgm",
        "artists",
        ["name"],
        postgresql_using="gin",
        postgresql_ops={"name": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_albums_title_trgm",
        "albums",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_albums_title_trgm", table_name="albums")
    op.drop_index("ix_artists_name_trgm", table_name="artists")
    op.drop_index("ix_songs_search_vector", table_name="songs")
    op.drop_column("songs", "search_vector")
