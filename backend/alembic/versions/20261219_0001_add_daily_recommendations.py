"""add daily recommendation snapshot table

Revision ID: 20261219_0001
Revises: 20261218_0001
Create Date: 2026-12-19
"""

from alembic import op
import sqlalchemy as sa


revision = "20261219_0001"
down_revision = "20261218_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_recommendations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_key", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False, server_default=""),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("cover", sa.Text(), nullable=False, server_default=""),
        sa.Column("rating", sa.Numeric(4, 2), nullable=True),
        sa.Column("rating_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("labels", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("fetched_date", sa.Date(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("movie_id", sa.Uuid(), nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("storage_task_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["movie_id"], ["movies.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["storage_task_id"],
            ["storage_main_tasks.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_date",
            "source_key",
            name="uq_daily_recommendations_event_source",
        ),
    )
    op.create_index(
        "idx_daily_recommendations_active_position",
        "daily_recommendations",
        ["is_active", "position"],
    )
    op.create_index(
        "idx_daily_recommendations_event_date",
        "daily_recommendations",
        ["event_date"],
    )
    op.create_index(
        "idx_daily_recommendations_movie_id",
        "daily_recommendations",
        ["movie_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_daily_recommendations_movie_id", table_name="daily_recommendations")
    op.drop_index("idx_daily_recommendations_event_date", table_name="daily_recommendations")
    op.drop_index(
        "idx_daily_recommendations_active_position",
        table_name="daily_recommendations",
    )
    op.drop_table("daily_recommendations")
