"""add recommendation refresh schedule table

Revision ID: 20261220_0004
Revises: 20261220_0003
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "20261220_0004"
down_revision = "20261220_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recommendation_refresh_schedules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tab", sa.String(length=32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("schedule_type", sa.String(length=20), nullable=False, server_default="daily"),
        sa.Column("time_of_day", sa.String(length=5), nullable=False, server_default="00:15"),
        sa.Column("weekdays", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=20), nullable=True),
        sa.Column("last_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tab", name="uq_recommendation_refresh_schedules_tab"),
    )


def downgrade() -> None:
    op.drop_table("recommendation_refresh_schedules")
