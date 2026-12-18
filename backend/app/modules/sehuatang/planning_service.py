from copy import copy
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from backend.app.models.sehuatang import SehuatangDailyPlan, SehuatangAction
from .planner import build_daily_slots, TZ


def ensure_daily_plan(db, account, now, rng):
    from .weekly import ensure_weekly_plan, apply_rest_day

    day = now.astimezone(TZ).date()
    weekly = ensure_weekly_plan(db, account, now, rng) if account.enabled else None
    resting = weekly is not None and day.isoformat() in weekly.rest_days
    plan = db.scalar(
        select(SehuatangDailyPlan).where(
            SehuatangDailyPlan.account_id == account.id,
            SehuatangDailyPlan.local_date == day,
        )
    )
    if plan:
        if resting:
            return apply_rest_day(db, account, plan, now, rng)
        if plan.config_version != account.config_version:
            return reconcile_remaining_plan(db, account, now, rng, plan=plan)
        return plan
    plan = SehuatangDailyPlan(
        account_id=account.id, local_date=day, config_version=account.config_version
    )
    try:
        with db.begin_nested():
            db.add(plan)
            db.flush()
    except IntegrityError:
        return db.scalar(
            select(SehuatangDailyPlan).where(
                SehuatangDailyPlan.account_id == account.id,
                SehuatangDailyPlan.local_date == day,
            )
        )
    if resting:
        return apply_rest_day(db, account, plan, now, rng)
    slots, note = build_daily_slots(account, now, rng)
    if not account.enabled or account.paused:
        slots = []
    for slot in slots:
        _add(db, account, plan, slot)
    plan.planned_reply_count = sum(s.kind == "reply" for s in slots)
    plan.planning_note = note
    db.commit()
    return plan


def _add(db, account, plan, slot):
    action = SehuatangAction(
        plan_id=plan.id,
        account_id=account.id,
        owner_id=account.owner_id,
        account_name_snapshot=account.name,
        local_date=plan.local_date,
        kind=slot.kind,
        slot_index=slot.slot_index,
        scheduled_at=slot.scheduled_at,
        expires_at=slot.expires_at,
    )
    db.add(action)
    return action


def reconcile_remaining_plan(db, account, now, rng, *, plan=None):
    if plan is None:
        day = now.astimezone(TZ).date()
        plan = db.scalar(
            select(SehuatangDailyPlan).where(
                SehuatangDailyPlan.account_id == account.id,
                SehuatangDailyPlan.local_date == day,
            )
        )
        if plan is None:
            return ensure_daily_plan(db, account, now, rng)
    from .weekly import ensure_weekly_plan, apply_rest_day

    if account.enabled:
        weekly = ensure_weekly_plan(db, account, now, rng)
        if plan.local_date.isoformat() in weekly.rest_days:
            return apply_rest_day(db, account, plan, now, rng)
    rows = db.scalars(
        select(SehuatangAction).where(SehuatangAction.plan_id == plan.id)
    ).all()
    protected = [
        r
        for r in rows
        if (
            r.manual_requested
            and r.status == "pending"
            and plan.config_version == account.config_version
            and account.enabled
            and account.reply_enabled
            and not account.paused
        )
        or r.submitted_at
        or r.status in ("succeeded", "already_done", "unknown", "running")
    ]
    for r in rows:
        if r.status == "pending" and r not in protected:
            r.status = "cancelled"
    config = copy(account)
    config.signin_enabled = account.signin_enabled and not any(
        r.kind == "signin" for r in protected
    )
    config.reply_count = max(
        0, account.reply_count - sum(r.kind == "reply" for r in protected)
    )
    slots, note = build_daily_slots(
        config,
        now,
        rng,
        blocked_times=[
            r.confirmed_at or r.submitted_at or r.scheduled_at for r in protected
        ],
    )
    if not account.enabled or account.paused:
        slots = []
    next_index = max([r.slot_index for r in rows if r.kind == "reply"], default=-1) + 1
    for slot in slots:
        if slot.kind == "signin":
            old = next((r for r in rows if r.kind == "signin"), None)
            if old:
                old.status = "pending"
                old.scheduled_at = slot.scheduled_at
                old.expires_at = slot.expires_at
                continue
        else:
            slot.slot_index = next_index
            next_index += 1
        _add(db, account, plan, slot)
    plan.config_version = account.config_version
    plan.planning_note = note
    plan.planned_reply_count = sum(r.kind == "reply" for r in protected) + sum(
        s.kind == "reply" for s in slots
    )
    db.commit()
    return plan
