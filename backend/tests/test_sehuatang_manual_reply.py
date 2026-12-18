from datetime import datetime, date, timezone, timedelta
from random import Random
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from backend.app.models.sehuatang import (
    SehuatangAccount,
    SehuatangAction,
    SehuatangWeeklyPlan,
)
from backend.app.modules.sehuatang.planning_service import ensure_daily_plan

NOW = datetime(2026, 12, 18, 4, tzinfo=timezone.utc)


@pytest.fixture
def manual_account(db_session, test_user, monkeypatch):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("SEHUATANG_WRITES_VERIFIED", "1")
    monkeypatch.setattr("backend.app.modules.sehuatang.router.now", lambda: NOW)
    a = SehuatangAccount(
        owner_id=test_user.id,
        name="manual",
        enabled=True,
        session_status="authenticated",
        signin_enabled=False,
        reply_enabled=True,
        board_ids=["103"],
        reply_messages=["感谢分享"],
        reply_count=1,
    )
    db_session.add(a)
    db_session.flush()
    db_session.add(
        SehuatangWeeklyPlan(
            account_id=a.id, week_start=date(2026, 12, 14), rest_days=["2026-12-18"]
        )
    )
    db_session.commit()
    return a


def trigger(client, auth_headers, a):
    return client.post(f"/api/sehuatang/accounts/{a.id}/reply", headers=auth_headers)


def test_manual_reply_survives_rest_and_duplicate_request(
    client, auth_headers, db_session, manual_account
):
    a = manual_account
    first = trigger(client, auth_headers, a)
    assert first.status_code == 200
    second = trigger(client, auth_headers, a)
    assert second.status_code == 200
    assert first.json()["data"]["action_id"] == second.json()["data"]["action_id"]
    ensure_daily_plan(db_session, a, NOW, Random(1))
    action = db_session.scalar(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    )
    assert action.manual_requested and action.status == "pending"
    action.status = "unknown"
    action.submitted_at = NOW
    db_session.commit()
    assert trigger(client, auth_headers, a).status_code == 409


@pytest.mark.parametrize(
    "field,value",
    [
        ("enabled", False),
        ("reply_enabled", False),
        ("paused", True),
        ("session_status", "needs_attention"),
        ("board_ids", []),
        ("reply_messages", []),
    ],
)
def test_manual_reply_requires_ready_account(
    client, auth_headers, db_session, manual_account, field, value
):
    setattr(manual_account, field, value)
    db_session.commit()
    assert trigger(client, auth_headers, manual_account).status_code == 409


def test_manual_reply_honors_window_spacing_and_quota(
    client, auth_headers, db_session, manual_account
):
    a = manual_account
    a.last_operation_at = NOW - timedelta(seconds=20)
    db_session.commit()
    assert trigger(client, auth_headers, a).status_code == 200
    action = db_session.scalar(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    )
    from backend.app.modules.sehuatang.planner import utc

    assert utc(action.scheduled_at) >= NOW + timedelta(seconds=280)
    action.status = "succeeded"
    action.submitted_at = NOW
    db_session.commit()
    assert trigger(client, auth_headers, a).status_code == 409


def test_manual_reply_rejects_expired_window(
    client, auth_headers, db_session, manual_account
):
    manual_account.reply_window_end = 60
    db_session.commit()
    assert trigger(client, auth_headers, manual_account).status_code == 409


def test_manual_reply_preserves_write_gate(
    client, auth_headers, manual_account, monkeypatch
):
    monkeypatch.delenv("SEHUATANG_WRITES_VERIFIED")
    assert trigger(client, auth_headers, manual_account).status_code == 409


def test_manual_reply_reuses_automatic_slot_and_keeps_other_action_spacing(
    client, auth_headers, db_session, manual_account
):
    a = manual_account
    weekly = db_session.scalar(select(SehuatangWeeklyPlan))
    weekly.rest_days = []
    a.signin_enabled = True
    a.reply_count = 2
    db_session.commit()
    plan = ensure_daily_plan(db_session, a, NOW, Random(2))
    before = db_session.scalars(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    ).all()
    visit = db_session.scalar(
        select(SehuatangAction).where(SehuatangAction.kind == "signin")
    )
    visit.scheduled_at = NOW + timedelta(seconds=100)
    db_session.commit()
    r = trigger(client, auth_headers, a)
    assert r.status_code == 200
    after = db_session.scalars(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    ).all()
    assert len(before) == len(after) == 2
    from backend.app.modules.sehuatang.planner import utc

    manual = next(x for x in after if x.manual_requested)
    assert (
        abs((utc(manual.scheduled_at) - utc(visit.scheduled_at)).total_seconds()) >= 300
    )
    # Explicit reconciliation must preserve the already-requested action.
    from backend.app.modules.sehuatang.planning_service import reconcile_remaining_plan

    reconcile_remaining_plan(db_session, a, NOW, Random(3), plan=plan)
    assert manual.status == "pending"


def test_manual_reply_owner_scope(
    client, auth_headers, db_session, other_user, monkeypatch
):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    a = SehuatangAccount(owner_id=other_user.id, name="private")
    db_session.add(a)
    db_session.commit()
    assert trigger(client, auth_headers, a).status_code == 404
    assert client.post(f"/api/sehuatang/accounts/{a.id}/reply").status_code in (
        401,
        403,
    )


def test_manual_reply_is_executed_once_on_rest_day(
    client, auth_headers, db_session, manual_account, monkeypatch
):
    from sqlalchemy.orm import sessionmaker
    from backend.app.modules.sehuatang.credentials import CredentialCipher
    from backend.app.modules.sehuatang.executor import execute_action
    from backend.tests.test_sehuatang_executor import Site

    a = manual_account
    cipher = CredentialCipher.from_environment()
    a.encrypted_credentials = cipher.encrypt(
        {"cookies": [{"name": "auth", "value": "fake", "domain": "www.sehuatang.org"}]}
    )
    db_session.commit()
    assert trigger(client, auth_headers, a).status_code == 200
    action = db_session.scalar(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    )
    Site.writes = []
    kwargs = dict(
        session_factory=sessionmaker(bind=db_session.get_bind()),
        site_factory=Site,
        cipher=cipher,
        clock=lambda: NOW,
        rng=Random(1),
    )
    execute_action(action.id, **kwargs)
    execute_action(action.id, **kwargs)
    assert Site.writes == [("1", "感谢分享")]
    db_session.refresh(action)
    assert action.status == "unknown" and action.manual_requested


def test_manual_flag_migration_roundtrip_preserves_existing_rows():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, text, inspect
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = (
        Path(__file__).parents[1]
        / "alembic/versions/20261218_0001_manual_sehuatang_reply.py"
    )
    spec = importlib.util.spec_from_file_location("manual_reply_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            text("create table sehuatang_actions (id integer primary key, status text)")
        )
        conn.execute(text("insert into sehuatang_actions values (1, 'succeeded')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            assert (
                conn.execute(
                    text("select manual_requested from sehuatang_actions where id=1")
                ).scalar()
                == 0
            )
            migration.downgrade()
            assert "manual_requested" not in {
                c["name"] for c in inspect(conn).get_columns("sehuatang_actions")
            }
            migration.upgrade()
            assert (
                conn.execute(
                    text("select status from sehuatang_actions where id=1")
                ).scalar()
                == "succeeded"
            )
    engine.dispose()


def test_expired_manual_request_cannot_be_requeued_as_active(
    client, auth_headers, db_session, manual_account, monkeypatch
):
    assert trigger(client, auth_headers, manual_account).status_code == 200
    monkeypatch.setattr(
        "backend.app.modules.sehuatang.router.now", lambda: NOW + timedelta(hours=1)
    )
    manual_account.reply_window_end = 12 * 60 + 1
    action = db_session.scalar(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    )
    action.expires_at = NOW + timedelta(minutes=1)
    db_session.commit()
    assert trigger(client, auth_headers, manual_account).status_code == 409


def test_configuration_change_cancels_unexecuted_manual_request(
    client, auth_headers, db_session, manual_account
):
    assert trigger(client, auth_headers, manual_account).status_code == 200
    action = db_session.scalar(
        select(SehuatangAction).where(SehuatangAction.kind == "reply")
    )
    manual_account.config_version += 1
    db_session.commit()
    ensure_daily_plan(db_session, manual_account, NOW, Random(3))
    assert action.status == "cancelled" and action.submitted_at is None
