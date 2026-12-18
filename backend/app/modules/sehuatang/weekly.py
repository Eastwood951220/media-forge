"""One stable weekly rest schedule per account; Monday to Sunday, Shanghai time."""

from datetime import datetime, time, timedelta
from copy import copy
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from backend.app.models.sehuatang import SehuatangWeeklyPlan, SehuatangAction
from .planner import TZ, utc, build_daily_slots


def ensure_weekly_plan(db, account, now, rng):
    today = now.astimezone(TZ).date()
    monday = today - timedelta(days=today.weekday())
    plan = db.scalar(
        select(SehuatangWeeklyPlan).where(
            SehuatangWeeklyPlan.account_id == account.id,
            SehuatangWeeklyPlan.week_start == monday,
        )
    )
    if plan:
        return plan
    already_acted = db.scalar(
        select(SehuatangAction.id)
        .where(
            SehuatangAction.account_id == account.id,
            SehuatangAction.local_date == today,
            (SehuatangAction.submitted_at.is_not(None))
            | (SehuatangAction.status.in_(["succeeded", "already_done", "running"])),
        )
        .limit(1)
    )
    candidates = [
        today + timedelta(days=i)
        for i in range(7 - today.weekday())
        if i > 0 or not already_acted
    ]
    desired = rng.choice([1, 2])
    count = min(desired, len(candidates))
    rest = sorted(d.isoformat() for d in rng.sample(candidates, count))
    plan = SehuatangWeeklyPlan(
        account_id=account.id,
        week_start=monday,
        rest_days=rest,
        planning_note=(
            "本周剩余可休息日期不足；不追溯修改已执行日期" if count < desired else None
        ),
    )
    try:
        with db.begin_nested():
            db.add(plan)
            db.flush()
    except IntegrityError:
        return db.scalar(
            select(SehuatangWeeklyPlan).where(
                SehuatangWeeklyPlan.account_id == account.id,
                SehuatangWeeklyPlan.week_start == monday,
            )
        )
    db.commit()
    return plan


def apply_rest_day(db, account, plan, now, rng):
    rows = db.scalars(
        select(SehuatangAction).where(SehuatangAction.plan_id == plan.id)
    ).all()
    for row in rows:
        if (
            row.status == "pending"
            and row.kind == "reply"
            and not (
                row.manual_requested
                and account.enabled
                and account.reply_enabled
                and not account.paused
                and plan.config_version == account.config_version
            )
        ):
            row.status = "cancelled"
            row.safe_message = "每周随机休息日，取消未执行回帖"
    if not any(row.kind == "rest" for row in rows):
        midnight = datetime.combine(plan.local_date, time(), TZ)
        db.add(
            SehuatangAction(
                plan_id=plan.id,
                account_id=account.id,
                owner_id=account.owner_id,
                account_name_snapshot=account.name,
                local_date=plan.local_date,
                kind="rest",
                slot_index=0,
                scheduled_at=midnight,
                expires_at=midnight + timedelta(days=1),
                status="skipped",
                safe_message="每周随机休息日：暂停回帖，每日访问照常",
            )
        )
    # Preserve stable pending visits, but revive visits cancelled by the old
    # all-actions rest policy. Completed/uncertain actions must never repeat.
    visit = next((r for r in rows if r.kind == "signin"), None)
    if (
        visit
        and visit.status == "pending"
        and (
            plan.config_version != account.config_version
            or not account.enabled
            or account.paused
            or not account.signin_enabled
        )
    ):
        visit.status = "cancelled"
    may_plan = visit is None or (visit.status == "cancelled" and not visit.submitted_at)
    if may_plan and account.enabled and not account.paused and account.signin_enabled:
        config = copy(account)
        config.reply_enabled = False
        slots, _ = build_daily_slots(
            config,
            now,
            rng,
            blocked_times=[
                r.confirmed_at or r.submitted_at or r.scheduled_at
                for r in rows
                if r.submitted_at
                or r.status in ("running", "unknown", "succeeded", "already_done")
            ],
        )
        if slots:
            from .planning_service import _add

            slot = slots[0]
            if visit is None:
                _add(db, account, plan, slot)
            else:
                visit.status = "pending"
                visit.scheduled_at = slot.scheduled_at
                visit.expires_at = slot.expires_at
                visit.safe_message = None
    plan.planning_note = "本周随机休息日，不回帖；每日访问照常"
    plan.planned_reply_count = sum(
        r.kind == "reply"
        and (
            r.submitted_at is not None
            or r.status
            in ("pending", "running", "unknown", "succeeded", "already_done")
        )
        for r in rows
    )
    plan.config_version = account.config_version
    db.commit()
    return plan
