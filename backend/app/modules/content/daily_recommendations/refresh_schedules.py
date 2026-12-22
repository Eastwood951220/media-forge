from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.recommendation_refresh_schedule import RecommendationRefreshSchedule

TZ = ZoneInfo("Asia/Shanghai")

REFRESH_SCHEDULE_TABS = ("daily", "playback", "top250", "ranking")
REFRESH_SCHEDULE_LABELS = {
    "daily": "每日推荐",
    "playback": "热播",
    "top250": "TOP250",
    "ranking": "排行",
}
DEFAULT_REFRESH_SCHEDULES: dict[str, dict[str, Any]] = {
    "daily": {
        "enabled": True,
        "schedule_type": "daily",
        "time_of_day": "00:15",
        "weekdays": [],
    },
    "playback": {
        "enabled": False,
        "schedule_type": "daily",
        "time_of_day": "01:00",
        "weekdays": [],
    },
    "top250": {
        "enabled": False,
        "schedule_type": "daily",
        "time_of_day": "02:00",
        "weekdays": [],
    },
    "ranking": {
        "enabled": False,
        "schedule_type": "daily",
        "time_of_day": "01:30",
        "weekdays": [],
    },
}

_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _as_local(moment: datetime | None = None) -> datetime:
    current = moment or datetime.now(TZ)
    if current.tzinfo is None:
        return current.replace(tzinfo=TZ)
    return current.astimezone(TZ)


def normalize_schedule_weekdays(schedule_type: str, weekdays: list[int] | None) -> list[int]:
    if schedule_type == "daily":
        return []
    normalized = sorted(set(weekdays or []))
    if not normalized:
        raise ValueError("每周定时至少选择一天")
    if any(not isinstance(day, int) or isinstance(day, bool) or day < 0 or day > 6 for day in normalized):
        raise ValueError("星期只能是 0 到 6")
    return normalized


def calculate_next_refresh_run(
    schedule_type: str,
    time_of_day: str,
    weekdays: list[int] | None = None,
    *,
    now: datetime | None = None,
) -> datetime:
    if schedule_type not in {"daily", "weekly"}:
        raise ValueError(f"不支持的定时周期: {schedule_type}")
    if not _TIME_RE.fullmatch(time_of_day or ""):
        raise ValueError("刷新时间必须是 HH:mm")
    hour, minute = [int(part) for part in time_of_day.split(":", 1)]
    current = _as_local(now)
    if schedule_type == "daily":
        candidate = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return candidate if candidate > current else candidate + timedelta(days=1)

    normalized = normalize_schedule_weekdays(schedule_type, weekdays)
    for offset in range(0, 8):
        candidate_day = current + timedelta(days=offset)
        if candidate_day.weekday() not in normalized:
            continue
        candidate = candidate_day.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate > current:
            return candidate
    raise ValueError("无法计算下次执行时间")


def _next_run_for(
    schedule_type: str,
    time_of_day: str,
    weekdays: list[int] | None,
    *,
    enabled: bool,
    now: datetime | None = None,
) -> datetime | None:
    if not enabled:
        return None
    return calculate_next_refresh_run(
        schedule_type,
        time_of_day,
        weekdays,
        now=now,
    )


def serialize_refresh_schedule(
    row: RecommendationRefreshSchedule,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    next_run_at = _next_run_for(
        row.schedule_type,
        row.time_of_day,
        row.weekdays,
        enabled=row.enabled,
        now=now,
    )
    return {
        "tab": row.tab,
        "label": REFRESH_SCHEDULE_LABELS.get(row.tab, row.tab),
        "enabled": row.enabled,
        "schedule_type": row.schedule_type,
        "time_of_day": row.time_of_day,
        "weekdays": list(row.weekdays or []),
        "next_run_at": next_run_at.isoformat() if next_run_at else None,
        "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
        "last_status": row.last_status,
        "last_message": row.last_message,
    }


def ensure_refresh_schedules(db: Session) -> list[RecommendationRefreshSchedule]:
    now = datetime.now(TZ)

    def load_existing() -> dict[str, RecommendationRefreshSchedule]:
        rows = db.scalars(select(RecommendationRefreshSchedule)).all()
        return {row.tab: row for row in rows}

    existing = load_existing()
    created = False
    for tab in REFRESH_SCHEDULE_TABS:
        if tab in existing:
            continue
        defaults = DEFAULT_REFRESH_SCHEDULES[tab]
        row = RecommendationRefreshSchedule(
            tab=tab,
            enabled=bool(defaults["enabled"]),
            schedule_type=str(defaults["schedule_type"]),
            time_of_day=str(defaults["time_of_day"]),
            weekdays=list(defaults["weekdays"]),
            next_run_at=_next_run_for(
                str(defaults["schedule_type"]),
                str(defaults["time_of_day"]),
                list(defaults["weekdays"]),
                enabled=bool(defaults["enabled"]),
                now=now,
            ),
        )
        db.add(row)
        existing[tab] = row
        created = True
    if created:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = load_existing()
        else:
            for row in existing.values():
                db.refresh(row)
    return [existing[tab] for tab in REFRESH_SCHEDULE_TABS if tab in existing]


def _validate_schedule_item(item: Any) -> dict[str, Any]:
    if hasattr(item, "model_dump"):
        data = item.model_dump()
    elif isinstance(item, dict):
        data = dict(item)
    else:
        raise ValueError("定时刷新配置格式无效")

    tab = str(data.get("tab") or "")
    if tab not in REFRESH_SCHEDULE_TABS:
        raise ValueError(f"不支持的刷新页面: {tab}")
    schedule_type = str(data.get("schedule_type") or "")
    if schedule_type not in {"daily", "weekly"}:
        raise ValueError(f"不支持的定时周期: {schedule_type}")
    time_of_day = str(data.get("time_of_day") or "")
    if not _TIME_RE.fullmatch(time_of_day):
        raise ValueError("刷新时间必须是 HH:mm")
    enabled = bool(data.get("enabled", False))
    if schedule_type == "weekly" and not enabled:
        weekdays = sorted(set(data.get("weekdays") or []))
        if any(not isinstance(day, int) or isinstance(day, bool) or day < 0 or day > 6 for day in weekdays):
            raise ValueError("星期只能是 0 到 6")
    else:
        weekdays = normalize_schedule_weekdays(schedule_type, data.get("weekdays"))
    return {
        "tab": tab,
        "enabled": enabled,
        "schedule_type": schedule_type,
        "time_of_day": time_of_day,
        "weekdays": weekdays,
    }


def update_refresh_schedules(
    db: Session,
    items: list[Any],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    existing = {row.tab: row for row in ensure_refresh_schedules(db)}
    validated: list[dict[str, Any]] = []
    seen_tabs: set[str] = set()
    for item in items or []:
        data = _validate_schedule_item(item)
        if data["tab"] in seen_tabs:
            raise ValueError(f"定时刷新页面重复: {data['tab']}")
        seen_tabs.add(data["tab"])
        validated.append(data)
    if not validated:
        raise ValueError("至少提供一项定时刷新配置")

    current = _as_local(now)
    for data in validated:
        row = existing[data["tab"]]
        row.enabled = data["enabled"]
        row.schedule_type = data["schedule_type"]
        row.time_of_day = data["time_of_day"]
        row.weekdays = data["weekdays"]
        row.next_run_at = _next_run_for(
            data["schedule_type"],
            data["time_of_day"],
            data["weekdays"],
            enabled=data["enabled"],
            now=current,
        )
    db.commit()
    for row in existing.values():
        db.refresh(row)
    return [
        serialize_refresh_schedule(existing[tab], now=current)
        for tab in REFRESH_SCHEDULE_TABS
        if tab in existing
    ]


def list_refresh_schedules(db: Session) -> list[dict[str, Any]]:
    rows = ensure_refresh_schedules(db)
    now = datetime.now(TZ)
    return [serialize_refresh_schedule(row, now=now) for row in rows]


def get_refresh_schedule(db: Session, tab: str) -> RecommendationRefreshSchedule:
    rows = {row.tab: row for row in ensure_refresh_schedules(db)}
    if tab not in rows:
        raise ValueError(f"不支持的刷新页面: {tab}")
    return rows[tab]


def record_refresh_result(
    db: Session,
    tab: str,
    *,
    status: str,
    message: str,
    run_at: datetime | None = None,
) -> RecommendationRefreshSchedule:
    row = get_refresh_schedule(db, tab)
    current = _as_local(run_at)
    row.last_run_at = current
    row.last_status = status
    row.last_message = message[:1000]
    row.next_run_at = _next_run_for(
        row.schedule_type,
        row.time_of_day,
        row.weekdays,
        enabled=row.enabled,
        now=current,
    )
    db.commit()
    db.refresh(row)
    return row
