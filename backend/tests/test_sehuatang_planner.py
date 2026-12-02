from datetime import datetime, timezone
from random import Random
from backend.app.models.sehuatang import SehuatangAccount
from backend.app.modules.sehuatang.planner import build_daily_slots


def account(**kw):
    values = dict(
        enabled=True,
        signin_enabled=True,
        reply_enabled=True,
        signin_window_start=0,
        signin_window_end=1440,
        reply_window_start=0,
        reply_window_end=1440,
        reply_count=5,
    )
    values.update(kw)
    return SehuatangAccount(**values)


def test_random_times_in_remaining_day_and_minimum_spacing():
    now = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
    slots, note = build_daily_slots(account(), now, Random(1))
    assert len(slots) == 6
    times = sorted(s.scheduled_at for s in slots)
    assert all(now <= t < datetime(2026, 12, 2, 16, tzinfo=timezone.utc) for t in times)
    assert all((b - a).total_seconds() >= 300 for a, b in zip(times, times[1:]))
    assert slots == build_daily_slots(account(), now, Random(1))[0]


def test_insufficient_window_terminates_and_prioritizes_signin():
    now = datetime(2026, 12, 2, 15, 59, tzinfo=timezone.utc)
    slots, note = build_daily_slots(account(), now, Random(1))
    assert len(slots) == 1 and slots[0].kind == "signin" and note


def test_expired_window_never_catches_up():
    now = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
    slots, _ = build_daily_slots(
        account(signin_window_end=60, reply_window_end=60), now, Random(1)
    )
    assert slots == []
