"""Feature migration roundtrip; never loads the user's runtime DB configuration."""

from pathlib import Path
from unittest.mock import patch
import uuid
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from backend.app.models.user import User
from backend.tests.sehuatang_postgres_helpers import postgres_schema

ROOT = Path(__file__).resolve().parents[2]
FEATURE_TABLES = {
    "sehuatang_accounts",
    "sehuatang_daily_plans",
    "sehuatang_weekly_plans",
    "sehuatang_actions",
    "sehuatang_account_leases",
}


def test_postgres_feature_upgrade_downgrade_upgrade_preserves_existing_users():
    with postgres_schema() as (engine, factory, url):
        # Only dependency of these five new tables: an existing users table.
        User.__table__.create(engine)
        user_id = uuid.uuid4()
        with factory() as db:
            db.add(
                User(
                    id=user_id,
                    username="migration-fixture",
                    hashed_password="fake-only",
                )
            )
            db.commit()
        cfg = Config(str(ROOT / "backend/alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend/alembic"))
        cfg.set_main_option(
            "sqlalchemy.url",
            url.render_as_string(hide_password=False).replace("%", "%%"),
        )
        with patch("shared.runtime_config.load_runtime_config", return_value={}):
            command.stamp(cfg, "20261112_0002")
            command.upgrade(cfg, "20261202_0002")
            assert FEATURE_TABLES <= set(inspect(engine).get_table_names())
            assert any(
                c["column_names"] == ["owner_id"]
                for c in inspect(engine).get_unique_constraints("sehuatang_accounts")
            )
            assert "started_at" in {
                c["name"] for c in inspect(engine).get_columns("sehuatang_actions")
            }
            command.downgrade(cfg, "20261112_0002")
            assert not FEATURE_TABLES & set(inspect(engine).get_table_names())
            with engine.connect() as conn:
                assert conn.scalar(text("select count(*) from users")) == 1
            command.upgrade(cfg, "20261202_0002")
            assert FEATURE_TABLES <= set(inspect(engine).get_table_names())
            with engine.connect() as conn:
                assert (
                    conn.scalar(text("select version_num from alembic_version"))
                    == "20261202_0002"
                )


def test_postgres_backup_restores_encrypted_accounts_and_history(tmp_path):
    import os
    import shutil
    import subprocess
    from datetime import datetime, date, timezone
    from cryptography.fernet import Fernet
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from shared.database.models.base import Base
    from backend.app.models.sehuatang import (
        SehuatangAccount,
        SehuatangDailyPlan,
        SehuatangAction,
        SehuatangWeeklyPlan,
    )

    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        import pytest

        pytest.skip("pg_dump/pg_restore needed for recovery rehearsal")
    with postgres_schema() as (engine, factory, url):
        tables = [User.__table__] + [
            t for t in Base.metadata.tables.values() if t.name.startswith("sehuatang_")
        ]
        Base.metadata.create_all(engine, tables=tables)
        cipher = Fernet(Fernet.generate_key())
        uid, aid, pid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        encrypted = cipher.encrypt(b"fake-backup-credential").decode()
        with factory() as db:
            db.add(
                User(id=uid, username="restore-fixture", hashed_password="fake-only")
            )
            db.commit()
            db.add(
                SehuatangAccount(
                    id=aid,
                    owner_id=uid,
                    name="restore account",
                    encrypted_credentials=encrypted,
                )
            )
            db.commit()
            db.add(
                SehuatangDailyPlan(id=pid, account_id=aid, local_date=date(2026, 12, 2))
            )
            db.add(
                SehuatangWeeklyPlan(
                    account_id=aid,
                    week_start=date(2026, 11, 30),
                    rest_days=["2026-12-04"],
                )
            )
            db.commit()
            now = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
            db.add(
                SehuatangAction(
                    plan_id=pid,
                    account_id=aid,
                    owner_id=uid,
                    account_name_snapshot="restore account",
                    local_date=date(2026, 12, 2),
                    kind="reply",
                    slot_index=0,
                    status="unknown",
                    scheduled_at=now,
                    expires_at=now,
                    message_snapshot="fake reply",
                )
            )
            db.commit()
        schema = url.query["options"].split("=")[-1]
        backup = tmp_path / "synthetic-forum.dump"
        env = {
            **os.environ,
            "PGHOST": url.host,
            "PGPORT": str(url.port or 5432),
            "PGUSER": url.username,
            "PGDATABASE": url.database,
        }
        if url.password:
            env["PGPASSWORD"] = url.password
        subprocess.run(
            ["pg_dump", "-Fc", "-n", schema, "-f", str(backup)],
            env=env,
            check=True,
            capture_output=True,
        )
        assert backup.stat().st_size > 0
        copy_name = "sehuatang_restore_" + uuid.uuid4().hex
        admin = create_engine(url, isolation_level="AUTOCOMMIT")
        copy_engine = None
        try:
            with admin.connect() as conn:
                conn.execute(text(f'CREATE DATABASE "{copy_name}"'))
            subprocess.run(
                ["pg_restore", "--no-owner", "--no-acl", "-d", copy_name, str(backup)],
                env=env,
                check=True,
                capture_output=True,
            )
            copy_engine = create_engine(url.set(database=copy_name))
            with sessionmaker(bind=copy_engine)() as db:
                restored = db.get(SehuatangAccount, aid)
                assert (
                    cipher.decrypt(restored.encrypted_credentials.encode())
                    == b"fake-backup-credential"
                )
                assert (
                    db.scalar(
                        select(SehuatangAction).where(SehuatangAction.account_id == aid)
                    ).status
                    == "unknown"
                )
                assert db.scalar(
                    select(SehuatangWeeklyPlan).where(
                        SehuatangWeeklyPlan.account_id == aid
                    )
                ).rest_days == ["2026-12-04"]
        finally:
            if copy_engine:
                copy_engine.dispose()
            with admin.connect() as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{copy_name}"'))
            admin.dispose()


def test_single_account_migration_does_not_delete_legacy_duplicates():
    import pytest
    from backend.app.models.sehuatang import SehuatangAccount

    with postgres_schema() as (engine, factory, url):
        User.__table__.create(engine)
        owner = uuid.uuid4()
        with factory() as db:
            db.add(
                User(id=owner, username="legacy-fixture", hashed_password="fake-only")
            )
            db.commit()
        cfg = Config(str(ROOT / "backend/alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend/alembic"))
        cfg.set_main_option(
            "sqlalchemy.url",
            url.render_as_string(hide_password=False).replace("%", "%%"),
        )
        with patch("shared.runtime_config.load_runtime_config", return_value={}):
            command.stamp(cfg, "20261112_0002")
            command.upgrade(cfg, "20261202_0001")
            with factory() as db:
                db.add_all(
                    [
                        SehuatangAccount(owner_id=owner, name="legacy one"),
                        SehuatangAccount(owner_id=owner, name="legacy two"),
                    ]
                )
                db.commit()
            with pytest.raises(RuntimeError, match="不会自动删除"):
                command.upgrade(cfg, "20261202_0002")
            with engine.connect() as connection:
                assert (
                    connection.scalar(text("select count(*) from sehuatang_accounts"))
                    == 2
                )
