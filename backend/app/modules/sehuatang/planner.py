from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from ..sehuatang.types import PlannedSlot

TZ = ZoneInfo("Asia/Shanghai")


def utc(value):
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def build_daily_slots(account, now, rng, *, blocked_times=()):
    now = utc(now)
    midnight = datetime.combine(now.astimezone(TZ).date(), time(), TZ).astimezone(
        timezone.utc
    )
    selected = []
    slots = []
    wanted = account.reply_count if account.reply_enabled else 0
    for kind, count in [
        ("signin", int(bool(account.signin_enabled))),
        ("reply", wanted),
    ]:
        start = midnight + timedelta(minutes=getattr(account, kind + "_window_start"))
        end = midnight + timedelta(minutes=getattr(account, kind + "_window_end"))
        lo = max(0, int((max(now, start) - midnight).total_seconds()) + 1)
        hi = int((end - midnight).total_seconds())
        candidates = list(range(lo, hi))
        for index in range(count):
            occupied = [
                *selected,
                *[int((utc(t) - midnight).total_seconds()) for t in blocked_times],
            ]
            candidates = [
                t for t in candidates if all(abs(t - old) >= 300 for old in occupied)
            ]
            if not candidates:
                break
            second = rng.choice(candidates)
            selected.append(second)
            slots.append(
                PlannedSlot(kind, index, midnight + timedelta(seconds=second), end)
            )
    note = (
        "剩余窗口或最小间隔不足，已减少今日操作数量"
        if len(slots) < wanted + int(bool(account.signin_enabled))
        else None
    )
    return slots, note
