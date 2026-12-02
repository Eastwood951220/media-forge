"""Add site-specific check-in, weekly rest and daily history."""

from alembic import op

revision = "20261202_0001"
down_revision = "20261112_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "\nCREATE TABLE sehuatang_accounts (\n\towner_id UUID NOT NULL, \n\tname VARCHAR(200) NOT NULL, \n\tsite_key VARCHAR(30) NOT NULL, \n\tbase_url VARCHAR(200) NOT NULL, \n\tauth_mode VARCHAR(20) NOT NULL, \n\tusername VARCHAR(200), \n\tquestion_id INTEGER NOT NULL, \n\tencrypted_credentials TEXT, \n\tencrypted_session TEXT, \n\tsession_ua TEXT, \n\tsession_status VARCHAR(30) NOT NULL, \n\tenabled BOOLEAN NOT NULL, \n\tsignin_enabled BOOLEAN NOT NULL, \n\treply_enabled BOOLEAN NOT NULL, \n\ttimezone VARCHAR(50) NOT NULL, \n\tsignin_window_start INTEGER NOT NULL, \n\tsignin_window_end INTEGER NOT NULL, \n\treply_window_start INTEGER NOT NULL, \n\treply_window_end INTEGER NOT NULL, \n\treply_count INTEGER NOT NULL, \n\tboard_ids JSONB NOT NULL, \n\treply_messages JSONB NOT NULL, \n\tconfig_version INTEGER NOT NULL, \n\tpaused BOOLEAN NOT NULL, \n\tpause_reason TEXT, \n\tlast_operation_at TIMESTAMP WITH TIME ZONE, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tCONSTRAINT pk_sehuatang_accounts PRIMARY KEY (id), \n\tCONSTRAINT uq_sehuatang_owner_name UNIQUE (owner_id, name), \n\tCONSTRAINT fk_sehuatang_accounts_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_sehuatang_accounts_owner_id ON sehuatang_accounts (owner_id)"
    )
    op.execute(
        "\nCREATE TABLE sehuatang_weekly_plans (\n\taccount_id UUID, \n\tweek_start DATE NOT NULL, \n\trest_days JSONB NOT NULL, \n\tplanning_note TEXT, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tCONSTRAINT pk_sehuatang_weekly_plans PRIMARY KEY (id), \n\tCONSTRAINT uq_sehuatang_account_week UNIQUE (account_id, week_start), \n\tCONSTRAINT fk_sehuatang_weekly_plans_account_id_sehuatang_accounts FOREIGN KEY(account_id) REFERENCES sehuatang_accounts (id) ON DELETE SET NULL\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_sehuatang_weekly_plans_account_id ON sehuatang_weekly_plans (account_id)"
    )
    op.execute(
        "\nCREATE TABLE sehuatang_daily_plans (\n\taccount_id UUID, \n\tlocal_date DATE NOT NULL, \n\ttimezone_snapshot VARCHAR(50) NOT NULL, \n\tconfig_version INTEGER NOT NULL, \n\tplanned_reply_count INTEGER NOT NULL, \n\tplanning_note TEXT, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tCONSTRAINT pk_sehuatang_daily_plans PRIMARY KEY (id), \n\tCONSTRAINT uq_sehuatang_account_day UNIQUE (account_id, local_date), \n\tCONSTRAINT fk_sehuatang_daily_plans_account_id_sehuatang_accounts FOREIGN KEY(account_id) REFERENCES sehuatang_accounts (id) ON DELETE SET NULL\n)\n\n"
    )
    op.execute(
        "\nCREATE TABLE sehuatang_actions (\n\tplan_id UUID NOT NULL, \n\taccount_id UUID, \n\towner_id UUID NOT NULL, \n\taccount_name_snapshot VARCHAR(200) NOT NULL, \n\tlocal_date DATE NOT NULL, \n\tkind VARCHAR(20) NOT NULL, \n\tslot_index INTEGER NOT NULL, \n\tscheduled_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tstatus VARCHAR(30) NOT NULL, \n\tattempt_count INTEGER NOT NULL, \n\tnext_attempt_at TIMESTAMP WITH TIME ZONE, \n\tlease_owner VARCHAR(100), \n\tlease_expires_at TIMESTAMP WITH TIME ZONE, \n\tboard_id VARCHAR(30), \n\ttid VARCHAR(30), \n\tmessage_snapshot TEXT, \n\tstarted_at TIMESTAMP WITH TIME ZONE, \n\tsubmitted_at TIMESTAMP WITH TIME ZONE, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tremote_post_id VARCHAR(30), \n\tremote_url TEXT, \n\terror_code VARCHAR(80), \n\tsafe_message TEXT, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tCONSTRAINT pk_sehuatang_actions PRIMARY KEY (id), \n\tCONSTRAINT uq_sehuatang_plan_slot UNIQUE (plan_id, kind, slot_index), \n\tCONSTRAINT uq_sehuatang_reply_day_tid UNIQUE (account_id, local_date, tid), \n\tCONSTRAINT fk_sehuatang_actions_plan_id_sehuatang_daily_plans FOREIGN KEY(plan_id) REFERENCES sehuatang_daily_plans (id), \n\tCONSTRAINT fk_sehuatang_actions_account_id_sehuatang_accounts FOREIGN KEY(account_id) REFERENCES sehuatang_accounts (id) ON DELETE SET NULL, \n\tCONSTRAINT fk_sehuatang_actions_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX idx_sehuatang_action_due ON sehuatang_actions (status, scheduled_at)"
    )
    op.execute(
        "CREATE INDEX ix_sehuatang_actions_account_id ON sehuatang_actions (account_id)"
    )
    op.execute(
        "CREATE INDEX ix_sehuatang_actions_owner_id ON sehuatang_actions (owner_id)"
    )
    op.execute(
        "\nCREATE TABLE sehuatang_account_leases (\n\taccount_id UUID NOT NULL, \n\ttoken VARCHAR(100) NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tCONSTRAINT pk_sehuatang_account_leases PRIMARY KEY (account_id), \n\tCONSTRAINT fk_sehuatang_account_leases_account_id_sehuatang_accounts FOREIGN KEY(account_id) REFERENCES sehuatang_accounts (id) ON DELETE CASCADE\n)\n\n"
    )


def downgrade():
    op.drop_table("sehuatang_account_leases")
    op.drop_table("sehuatang_actions")
    op.drop_table("sehuatang_daily_plans")
    op.drop_table("sehuatang_weekly_plans")
    op.drop_table("sehuatang_accounts")
