"""add recommendation ranking snapshot table

Revision ID: 20261220_0003
Revises: 20261220_0002
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "20261220_0003"
down_revision = "20261220_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recommendation_ranking_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tab", sa.Text(), nullable=False),
        sa.Column("filter_key", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_key", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False, server_default=""),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("cover", sa.Text(), nullable=False, server_default=""),
        sa.Column("rating", sa.Numeric(4, 2), nullable=True),
        sa.Column("rating_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("page_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "refreshed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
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
            "tab",
            "filter_key",
            "source_key",
            name="uq_recommendation_ranking_items_filter_source",
        ),
    )
    op.create_index(
        "idx_recommendation_ranking_items_filter_position",
        "recommendation_ranking_items",
        ["tab", "filter_key", "position"],
    )
    op.create_index(
        "idx_recommendation_ranking_items_movie_id",
        "recommendation_ranking_items",
        ["movie_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_recommendation_ranking_items_movie_id",
        table_name="recommendation_ranking_items",
    )
    op.drop_index(
        "idx_recommendation_ranking_items_filter_position",
        table_name="recommendation_ranking_items",
    )
    op.drop_table("recommendation_ranking_items")
