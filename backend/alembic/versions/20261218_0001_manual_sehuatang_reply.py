"""Record explicit manual reply requests independently of execution messages."""

from alembic import op
import sqlalchemy as sa

revision = "20261218_0001"
down_revision = "20261202_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "sehuatang_actions",
        sa.Column(
            "manual_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade():
    op.drop_column("sehuatang_actions", "manual_requested")
