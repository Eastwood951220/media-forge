"""Allow standalone crawler runs to retain their owner.

Revision ID: 20261108_0001
Revises: 20261105_0001
"""
from alembic import op
import sqlalchemy as sa

revision = "20261108_0001"
down_revision = "20261105_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("crawl_runs", sa.Column("owner_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_crawl_runs_owner_id_users", "crawl_runs", "users", ["owner_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_crawl_runs_owner_id", "crawl_runs", ["owner_id"])


def downgrade():
    op.drop_index("ix_crawl_runs_owner_id", table_name="crawl_runs")
    op.drop_constraint("fk_crawl_runs_owner_id_users", "crawl_runs", type_="foreignkey")
    op.drop_column("crawl_runs", "owner_id")
