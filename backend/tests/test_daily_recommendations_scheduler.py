from __future__ import annotations

from datetime import date, timedelta

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.modules.content.daily_recommendations import scheduler as scheduler_module
from backend.app.modules.content.daily_recommendations.scheduler import DailyRecommendationScheduler
from backend.tests.conftest import TestingSessionLocal


def _row(*, today: date, labels: list[str], key: str) -> DailyRecommendation:
    return DailyRecommendation(
        source_key=key,
        source_url=f"https://javdb.com/v/{key}",
        code=key.upper(),
        title="测试",
        cover="",
        rating=None,
        rating_count=0,
        release_date=today,
        tags=labels,
        labels=labels,
        event_date=today if any(label.startswith("today") for label in labels) else today - timedelta(days=1),
        fetched_date=today,
        page_number=1,
        position=1,
        is_active=True,
    )


def test_ensure_today_refreshes_yesterday_only_rows_even_if_fetched_today(
    monkeypatch,
    db_session,
) -> None:
    today = date(2026, 12, 20)
    monkeypatch.setattr(scheduler_module, "local_today", lambda: today)
    monkeypatch.setattr(scheduler_module, "get_session_factory", lambda: TestingSessionLocal)
    monkeypatch.setattr(
        scheduler_module,
        "rollover_recommendations",
        lambda db, **kwargs: {"transformed": 0, "deactivated": 0},
    )
    monkeypatch.setattr(
        scheduler_module,
        "prune_daily_recommendations",
        lambda db, **kwargs: 0,
    )
    refreshed: list[date] = []
    monkeypatch.setattr(
        scheduler_module,
        "refresh_daily_recommendations",
        lambda db, **kwargs: refreshed.append(kwargs.get("today")) or {"count": 8},
    )
    db_session.add(_row(today=today, labels=["yesterday_new"], key="old1"))
    db_session.commit()

    result = DailyRecommendationScheduler().ensure_today()

    assert refreshed == [today]
    assert result == {"count": 8}


def test_ensure_today_skips_refresh_when_today_labels_exist(monkeypatch, db_session) -> None:
    today = date(2026, 12, 20)
    monkeypatch.setattr(scheduler_module, "local_today", lambda: today)
    monkeypatch.setattr(scheduler_module, "get_session_factory", lambda: TestingSessionLocal)
    called: list[str] = []
    monkeypatch.setattr(
        scheduler_module,
        "refresh_daily_recommendations",
        lambda db, **kwargs: called.append("refresh") or {"count": 1},
    )
    db_session.add(_row(today=today, labels=["today_new"], key="new1"))
    db_session.commit()

    result = DailyRecommendationScheduler().ensure_today()

    assert result is None
    assert called == []


def test_start_schedules_midnight_rollover_and_hourly_refresh(monkeypatch) -> None:
    jobs: list[dict] = []

    class FakeScheduler:
        running = False

        def add_job(self, func, trigger, **kwargs):
            jobs.append({"func": func, "trigger": trigger, **kwargs})

        def start(self):
            self.running = True

        def shutdown(self, wait=False):
            self.running = False

    monkeypatch.setattr(
        scheduler_module,
        "BackgroundScheduler",
        lambda timezone=None: FakeScheduler(),
    )

    scheduler = DailyRecommendationScheduler()
    scheduler.start()

    rollover_jobs = [
        job for job in jobs
        if job["trigger"] == "cron" and job.get("hour") == 0 and job.get("minute") == 0
    ]
    hourly_jobs = [
        job for job in jobs
        if job["trigger"] == "cron" and job.get("minute") == 15 and "hour" not in job
    ]
    early_retry_jobs = [
        job for job in jobs
        if job["trigger"] == "cron" and job.get("hour") == 0 and job.get("minute") == "10,20,30"
    ]
    startup_jobs = [job for job in jobs if job["trigger"] == "date"]
    assert len(rollover_jobs) == 1
    assert len(hourly_jobs) == 1
    assert len(early_retry_jobs) == 1
    assert len(startup_jobs) == 1
