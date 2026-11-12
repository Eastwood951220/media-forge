"""Store schedule postprocessing rules and immutable execution snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261112_0002"
down_revision = "20261112_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("crawler_schedules", sa.Column("postprocess_config", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("crawler_schedule_runs", sa.Column("workflow_snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))


def downgrade():
    op.drop_column("crawler_schedule_runs", "workflow_snapshot")
    op.drop_column("crawler_schedules", "postprocess_config")
