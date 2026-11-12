"""Persist media linkage workflows and their scraping tasks.

Revision ID: 20261112_0001
Revises: 20261108_0001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261112_0001"
down_revision = "20261108_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "media_linkage_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_key", sa.String(100), unique=True, nullable=True),
        sa.Column("source_storage_task_id", sa.Uuid(), sa.ForeignKey("storage_main_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("step", sa.String(30), nullable=False),
        sa.Column("config_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("movie_ids", postgresql.JSONB(), nullable=False),
        sa.Column("context", postgresql.JSONB(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    op.create_index("ix_media_linkage_jobs_created_by", "media_linkage_jobs", ["created_by"])
    op.create_index("idx_media_linkage_due", "media_linkage_jobs", ["status", "next_run_at"])
    op.add_column("scraping_tasks", sa.Column("linkage_job_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_scraping_tasks_linkage_job_id_media_linkage_jobs", "scraping_tasks", "media_linkage_jobs", ["linkage_job_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_scraping_tasks_linkage_job_id", "scraping_tasks", ["linkage_job_id"])


def downgrade():
    op.drop_index("ix_scraping_tasks_linkage_job_id", "scraping_tasks")
    op.drop_constraint("fk_scraping_tasks_linkage_job_id_media_linkage_jobs", "scraping_tasks", type_="foreignkey")
    op.drop_column("scraping_tasks", "linkage_job_id")
    op.drop_index("idx_media_linkage_due", "media_linkage_jobs")
    op.drop_index("ix_media_linkage_jobs_created_by", "media_linkage_jobs")
    op.drop_table("media_linkage_jobs")
