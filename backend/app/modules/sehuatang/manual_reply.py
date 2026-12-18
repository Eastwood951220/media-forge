"""Queue an explicitly requested reply without bypassing the normal worker."""

import os
from datetime import datetime, time, timedelta
from fastapi import HTTPException
from sqlalchemy import select
from backend.app.models.sehuatang import SehuatangAction
from .planner import TZ, utc
from .planning_service import ensure_daily_plan


def queue_manual_reply(db, account, now, rng):
    if not account.enabled or not account.reply_enabled or account.paused:
        raise HTTPException(409, "请启用账号和自动回帖并解除暂停")
    if account.session_status != "authenticated":
        raise HTTPException(409, "请先通过登录检测")
    if not account.board_ids or not account.reply_messages:
        raise HTTPException(409, "请先保存板块和回复语句池")
    if os.getenv("SEHUATANG_WRITES_VERIFIED") != "1":
        raise HTTPException(409, "尚未完成站点回帖写入验收，未安排回复")
    now = utc(now)
    plan = ensure_daily_plan(db, account, now, rng)
    rows = db.scalars(
        select(SehuatangAction).where(SehuatangAction.plan_id == plan.id)
    ).all()
    replies = [r for r in rows if r.kind == "reply"]
    if any(r.status == "unknown" for r in replies):
        raise HTTPException(409, "今日存在结果不明的回帖，请先核实，不能重复发送")
    active = next(
        (
            r
            for r in replies
            if r.status == "running"
            or (
                r.manual_requested and r.status == "pending" and utc(r.expires_at) > now
            )
        ),
        None,
    )
    if active:
        return active
    pending = sorted(
        (r for r in replies if r.status == "pending"), key=lambda r: utc(r.scheduled_at)
    )
    action = pending[0] if pending else None
    spent = [
        r
        for r in replies
        if r.submitted_at
        or r.status in ("pending", "running", "unknown", "succeeded", "already_done")
    ]
    if len(spent) > account.reply_count or (
        action is None and len(spent) >= account.reply_count
    ):
        raise HTTPException(409, "今日回帖次数已达上限")
    midnight = datetime.combine(now.astimezone(TZ).date(), time(), TZ)
    start = utc(midnight + timedelta(minutes=account.reply_window_start))
    end = utc(midnight + timedelta(minutes=account.reply_window_end))
    scheduled = max(now, start)
    if account.last_operation_at:
        scheduled = max(
            scheduled, utc(account.last_operation_at) + timedelta(seconds=300)
        )
    occupied = sorted(
        utc(r.confirmed_at or r.submitted_at or r.scheduled_at)
        for r in rows
        if r is not action
        and r.kind != "rest"
        and (
            r.submitted_at
            or r.status
            in ("pending", "running", "unknown", "succeeded", "already_done")
        )
    )
    for other in occupied:
        if abs((scheduled - other).total_seconds()) < 300:
            scheduled = other + timedelta(seconds=300)
    if scheduled >= end:
        raise HTTPException(409, "回帖窗口已结束或剩余时间不足 5 分钟间隔")
    if action is None:
        action = SehuatangAction(
            plan_id=plan.id,
            account_id=account.id,
            owner_id=account.owner_id,
            account_name_snapshot=account.name,
            local_date=plan.local_date,
            kind="reply",
            slot_index=max((r.slot_index for r in replies), default=-1) + 1,
            scheduled_at=scheduled,
            expires_at=end,
        )
        db.add(action)
    action.manual_requested = True
    action.scheduled_at = scheduled
    action.expires_at = end
    action.next_attempt_at = None
    action.safe_message = "手动回复已排队（允许回帖休息日执行），尚未发表"
    plan.planned_reply_count = len(spent) + (1 if not pending else 0)
    db.commit()
    return action
