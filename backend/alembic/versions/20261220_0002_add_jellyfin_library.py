"""Persist Jellyfin movie library membership."""

import sqlalchemy as sa
from alembic import op

revision = "20261220_0002"
down_revision = "20261220_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("movies", sa.Column("jellyfin_library_id", sa.String(100), nullable=True))
    op.add_column("movies", sa.Column("jellyfin_library_name", sa.Text(), nullable=True))
    op.create_index("ix_movies_jellyfin_library_id", "movies", ["jellyfin_library_id"])


def downgrade() -> None:
    op.drop_index("ix_movies_jellyfin_library_id", table_name="movies")
    op.drop_column("movies", "jellyfin_library_name")
    op.drop_column("movies", "jellyfin_library_id")
