"""mark hidden system crawl tasks

Revision ID: 20261220_0001
Revises: 20261219_0001
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "20261220_0001"
down_revision = "20261219_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "crawl_tasks",
        sa.Column(
            "is_system",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_index(
        "idx_crawl_tasks_owner_system",
        "crawl_tasks",
        ["owner_id", "is_system"],
    )


def downgrade() -> None:
    op.drop_index("idx_crawl_tasks_owner_system", table_name="crawl_tasks")
    op.drop_column("crawl_tasks", "is_system")
