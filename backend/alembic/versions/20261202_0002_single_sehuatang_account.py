"""Limit each owner to one site account without silently deleting legacy records."""

from alembic import op
import sqlalchemy as sa

revision = "20261202_0002"
down_revision = "20261202_0001"
branch_labels = None
depends_on = None


def upgrade():
    duplicate = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT owner_id FROM sehuatang_accounts GROUP BY owner_id HAVING COUNT(*) > 1 LIMIT 1"
            )
        )
        .first()
    )
    if duplicate:
        raise RuntimeError(
            "存在配置了多个色花堂账号的用户，请先明确保留的账号；迁移不会自动删除账号或历史"
        )
    op.create_unique_constraint(
        "uq_sehuatang_single_owner", "sehuatang_accounts", ["owner_id"]
    )


def downgrade():
    op.drop_constraint(
        "uq_sehuatang_single_owner", "sehuatang_accounts", type_="unique"
    )
