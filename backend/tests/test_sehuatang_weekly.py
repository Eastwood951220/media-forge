from datetime import datetime, date, timezone
from random import Random
from sqlalchemy import select
from backend.app.models.sehuatang import (
    SehuatangAccount,
    SehuatangWeeklyPlan,
    SehuatangAction,
)
from backend.app.modules.sehuatang.weekly import ensure_weekly_plan
from backend.app.modules.sehuatang.planning_service import ensure_daily_plan

NOW = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)


def test_weekly_rest_days_are_persistent_and_one_or_two(db_session, test_user):
    a = SehuatangAccount(owner_id=test_user.id, name="weekly", enabled=True)
    db_session.add(a)
    db_session.commit()
    p = ensure_weekly_plan(db_session, a, NOW, Random(1))
    assert len(p.rest_days) in (1, 2)
    assert all("2026-12-02" <= d <= "2026-12-06" for d in p.rest_days)
    old = list(p.rest_days)
    assert ensure_weekly_plan(db_session, a, NOW, Random(9)).rest_days == old


def test_rest_day_keeps_visit_and_records_reply_rest(db_session, test_user):
    a = SehuatangAccount(
        owner_id=test_user.id, name="rest", enabled=True, reply_enabled=True
    )
    db_session.add(a)
    db_session.commit()
    db_session.add(
        SehuatangWeeklyPlan(
            account_id=a.id, week_start=date(2026, 11, 30), rest_days=["2026-12-02"]
        )
    )
    db_session.commit()
    p = ensure_daily_plan(db_session, a, NOW, Random(1))
    rows = db_session.scalars(
        select(SehuatangAction).where(SehuatangAction.plan_id == p.id)
    ).all()
    assert {r.kind for r in rows} == {"rest", "signin"}
    visit = next(r for r in rows if r.kind == "signin")
    assert visit.status == "pending"
    ensure_daily_plan(db_session, a, NOW, Random(9))
    assert (
        len(
            db_session.scalars(
                select(SehuatangAction).where(SehuatangAction.plan_id == p.id)
            ).all()
        )
        == 2
    )


def test_new_week_creates_new_rest_plan(db_session, test_user):
    a = SehuatangAccount(owner_id=test_user.id, name="weekly", enabled=True)
    db_session.add(a)
    db_session.commit()
    first = ensure_weekly_plan(db_session, a, NOW, Random(1))
    second = ensure_weekly_plan(
        db_session, a, datetime(2026, 12, 7, 1, tzinfo=timezone.utc), Random(2)
    )
    assert first.id != second.id and second.week_start == date(2026, 12, 7)
    assert len(second.rest_days) in (1, 2)


def test_rest_day_recovers_legacy_cancelled_visit_without_repeating_completed(
    db_session, test_user
):
    from backend.app.models.sehuatang import SehuatangDailyPlan

    a = SehuatangAccount(owner_id=test_user.id, name="legacy", enabled=True)
    db_session.add(a)
    db_session.flush()
    db_session.add(
        SehuatangWeeklyPlan(
            account_id=a.id, week_start=date(2026, 11, 30), rest_days=["2026-12-02"]
        )
    )
    p = SehuatangDailyPlan(
        account_id=a.id, local_date=NOW.date(), config_version=a.config_version
    )
    db_session.add(p)
    db_session.flush()
    action = SehuatangAction(
        plan_id=p.id,
        account_id=a.id,
        owner_id=a.owner_id,
        account_name_snapshot=a.name,
        local_date=NOW.date(),
        kind="signin",
        slot_index=0,
        scheduled_at=NOW,
        expires_at=NOW,
        status="cancelled",
        safe_message="每周随机休息日，取消未执行操作",
    )
    db_session.add(action)
    db_session.commit()
    ensure_daily_plan(db_session, a, NOW, Random(1))
    assert action.status == "pending" and action.expires_at > NOW.replace(tzinfo=None)
    action.status = "already_done"
    db_session.commit()
    ensure_daily_plan(db_session, a, NOW, Random(2))
    assert action.status == "already_done"
    assert (
        len(
            db_session.scalars(
                select(SehuatangAction).where(
                    SehuatangAction.plan_id == p.id, SehuatangAction.kind == "signin"
                )
            ).all()
        )
        == 1
    )
