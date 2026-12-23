"""Persist exact Jellyfin STRM bindings for deletion webhooks."""

import sqlalchemy as sa
from alembic import op

revision = "20261223_0001"
down_revision = "20261220_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("movies", sa.Column("jellyfin_delete_item_id", sa.String(32), nullable=True))
    op.add_column("movies", sa.Column("jellyfin_delete_path", sa.Text(), nullable=True))
    op.create_index("ix_movies_jellyfin_delete_item_id", "movies", ["jellyfin_delete_item_id"])


def downgrade() -> None:
    op.drop_index("ix_movies_jellyfin_delete_item_id", table_name="movies")
    op.drop_column("movies", "jellyfin_delete_path")
    op.drop_column("movies", "jellyfin_delete_item_id")
