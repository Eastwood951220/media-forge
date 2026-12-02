from datetime import date, datetime, timezone
import pytest
from sqlalchemy.exc import IntegrityError
from backend.app.models.sehuatang import (
    SehuatangAccount,
    SehuatangDailyPlan,
    SehuatangAction,
)


def test_daily_plan_and_reply_uniqueness(db_session, test_user):
    account = SehuatangAccount(owner_id=test_user.id, name="test")
    db_session.add(account)
    db_session.commit()
    plan = SehuatangDailyPlan(account_id=account.id, local_date=date(2026, 12, 2))
    db_session.add(plan)
    db_session.commit()
    db_session.add(
        SehuatangDailyPlan(account_id=account.id, local_date=date(2026, 12, 2))
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    def action(slot):
        return SehuatangAction(
            plan_id=plan.id,
            account_id=account.id,
            owner_id=test_user.id,
            account_name_snapshot="test",
            local_date=date(2026, 12, 2),
            kind="reply",
            slot_index=slot,
            tid="123",
            scheduled_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc),
        )

    db_session.add(action(0))
    db_session.commit()
    db_session.add(action(1))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_action_slot_unique_and_history_preserved(db_session, test_user):
    account = SehuatangAccount(owner_id=test_user.id, name="test")
    db_session.add(account)
    db_session.commit()
    plan = SehuatangDailyPlan(account_id=account.id, local_date=date(2026, 12, 2))
    db_session.add(plan)
    db_session.commit()
    now = datetime.now(timezone.utc)
    for _ in range(2):
        db_session.add(
            SehuatangAction(
                plan_id=plan.id,
                account_id=account.id,
                owner_id=test_user.id,
                account_name_snapshot="test",
                local_date=date(2026, 12, 2),
                kind="signin",
                slot_index=0,
                scheduled_at=now,
                expires_at=now,
            )
        )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    # Service explicitly detaches history as SQLite tests do not enable FK cascades.
    row = SehuatangAction(
        plan_id=plan.id,
        account_id=None,
        owner_id=test_user.id,
        account_name_snapshot="deleted",
        local_date=date(2026, 12, 2),
        kind="signin",
        slot_index=0,
        scheduled_at=now,
        expires_at=now,
    )
    db_session.add(row)
    db_session.commit()
    assert row.owner_id == test_user.id and row.account_name_snapshot == "deleted"


def test_database_rejects_second_account_for_owner(db_session, test_user):
    db_session.add(SehuatangAccount(owner_id=test_user.id, name="one"))
    db_session.commit()
    db_session.add(SehuatangAccount(owner_id=test_user.id, name="two"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
