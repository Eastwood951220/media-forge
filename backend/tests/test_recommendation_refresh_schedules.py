from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.models.recommendation_ranking import RecommendationRankingItem
from backend.app.models.recommendation_refresh_schedule import RecommendationRefreshSchedule
from backend.app.modules.content.daily_recommendations import refresh_schedules
from backend.app.modules.content.daily_recommendations import scheduler as scheduler_module
from backend.app.modules.content.daily_recommendations.scheduler import DailyRecommendationScheduler
from backend.app.modules.content.daily_recommendations.service import TZ
from backend.tests.conftest import TestingSessionLocal


def _headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_refresh_schedule_defaults_are_persisted_and_returned(client: TestClient, admin_user) -> None:
    headers = _headers(client)
    response = client.get(
        "/api/content/daily-recommendations/refresh-schedules",
        headers=headers,
    )
    assert response.status_code == 200
    rows = response.json()["data"]
    assert [row["tab"] for row in rows] == ["daily", "playback", "top250", "ranking"]
    by_tab = {row["tab"]: row for row in rows}
    assert by_tab["daily"]["enabled"] is True
    assert by_tab["daily"]["schedule_type"] == "daily"
    assert by_tab["daily"]["time_of_day"] == "00:15"
    assert by_tab["playback"]["enabled"] is False
    assert by_tab["top250"]["enabled"] is False
    assert by_tab["ranking"]["enabled"] is False
    assert all(row["next_run_at"] is None for row in rows[1:])

    with TestingSessionLocal() as db:
        persisted = db.scalars(select(RecommendationRefreshSchedule)).all()
    assert len(persisted) == 4


def test_refresh_schedule_update_validates_and_persists(client: TestClient, admin_user) -> None:
    headers = _headers(client)
    payload = {
        "schedules": [
            {
                "tab": "daily",
                "enabled": False,
                "schedule_type": "daily",
                "time_of_day": "00:15",
                "weekdays": [],
            },
            {
                "tab": "playback",
                "enabled": True,
                "schedule_type": "weekly",
                "time_of_day": "01:30",
                "weekdays": [1, 3],
            },
            {
                "tab": "top250",
                "enabled": True,
                "schedule_type": "daily",
                "time_of_day": "02:00",
                "weekdays": [],
            },
            {
                "tab": "ranking",
                "enabled": False,
                "schedule_type": "daily",
                "time_of_day": "03:00",
                "weekdays": [],
            },
        ]
    }
    response = client.put(
        "/api/content/daily-recommendations/refresh-schedules",
        json=payload,
        headers=headers,
    )
    assert response.status_code == 200
    rows = response.json()["data"]
    by_tab = {row["tab"]: row for row in rows}
    assert by_tab["daily"]["enabled"] is False
    assert by_tab["daily"]["next_run_at"] is None
    assert by_tab["playback"]["enabled"] is True
    assert by_tab["playback"]["schedule_type"] == "weekly"
    assert by_tab["playback"]["weekdays"] == [1, 3]
    assert by_tab["playback"]["next_run_at"] is not None
    assert by_tab["top250"]["next_run_at"] is not None
    assert by_tab["ranking"]["enabled"] is False

    with TestingSessionLocal() as db:
        playback = db.scalar(
            select(RecommendationRefreshSchedule).where(
                RecommendationRefreshSchedule.tab == "playback"
            )
        )
        assert playback is not None
        assert playback.enabled is True
        assert playback.schedule_type == "weekly"
        assert playback.weekdays == [1, 3]
        assert playback.time_of_day == "01:30"

    invalid_weekdays = client.put(
        "/api/content/daily-recommendations/refresh-schedules",
        json={
            "schedules": [
                {
                    "tab": "playback",
                    "enabled": True,
                    "schedule_type": "weekly",
                    "time_of_day": "01:30",
                    "weekdays": [],
                }
            ]
        },
        headers=headers,
    )
    assert invalid_weekdays.status_code == 400

    invalid_time = client.put(
        "/api/content/daily-recommendations/refresh-schedules",
        json={
            "schedules": [
                {
                    "tab": "ranking",
                    "enabled": True,
                    "schedule_type": "daily",
                    "time_of_day": "25:99",
                    "weekdays": [],
                }
            ]
        },
        headers=headers,
    )
    assert invalid_time.status_code == 400

    disabled_weekly = client.put(
        "/api/content/daily-recommendations/refresh-schedules",
        json={
            "schedules": [
                {
                    "tab": "ranking",
                    "enabled": False,
                    "schedule_type": "weekly",
                    "time_of_day": "03:00",
                    "weekdays": [],
                }
            ]
        },
        headers=headers,
    )
    assert disabled_weekly.status_code == 200
    disabled_by_tab = {row["tab"]: row for row in disabled_weekly.json()["data"]}
    assert disabled_by_tab["ranking"]["enabled"] is False
    assert disabled_by_tab["ranking"]["schedule_type"] == "weekly"
    assert disabled_by_tab["ranking"]["next_run_at"] is None


def test_calculate_next_refresh_run_for_daily_and_weekly() -> None:
    now = datetime(2026, 12, 20, 10, 0, tzinfo=TZ)  # Sunday
    daily_same_day = refresh_schedules.calculate_next_refresh_run(
        "daily", "11:30", [], now=now
    )
    assert daily_same_day == datetime(2026, 12, 20, 11, 30, tzinfo=TZ)
    daily_next_day = refresh_schedules.calculate_next_refresh_run(
        "daily", "09:00", [], now=now
    )
    assert daily_next_day == datetime(2026, 12, 21, 9, 0, tzinfo=TZ)
    weekly = refresh_schedules.calculate_next_refresh_run(
        "weekly", "08:00", [0, 2], now=now
    )
    assert weekly == datetime(2026, 12, 21, 8, 0, tzinfo=TZ)


class FakeScheduler:
    running = False

    def __init__(self, timezone=None) -> None:
        self.jobs: dict[str, dict] = {}

    def add_job(self, func, trigger, **kwargs):
        self.jobs[kwargs["id"]] = {"func": func, "trigger": trigger, **kwargs}

    def get_jobs(self):
        return list(self.jobs.values())

    def get_job(self, job_id):
        return self.jobs.get(job_id)

    def remove_job(self, job_id):
        self.jobs.pop(job_id, None)

    def start(self):
        self.running = True

    def shutdown(self, wait=False):
        self.running = False


def test_scheduler_configures_enabled_tabs_and_reloads(monkeypatch) -> None:
    monkeypatch.setattr(scheduler_module, "get_session_factory", lambda: TestingSessionLocal)
    fake_background = FakeScheduler()
    monkeypatch.setattr(
        scheduler_module,
        "BackgroundScheduler",
        lambda timezone=None: fake_background,
    )
    scheduler = DailyRecommendationScheduler()
    scheduler.start()

    assert "daily-recommendation-rollover" in fake_background.jobs
    assert "recommendation-refresh:daily" in fake_background.jobs
    assert "daily-recommendation-startup" in fake_background.jobs
    assert "recommendation-refresh:playback" not in fake_background.jobs
    daily_job = fake_background.jobs["recommendation-refresh:daily"]
    assert daily_job["func"] == scheduler.run_tab_job
    assert daily_job["args"] == ["daily"]

    with TestingSessionLocal() as db:
        refresh_schedules.update_refresh_schedules(
            db,
            [
                {
                    "tab": "daily",
                    "enabled": False,
                    "schedule_type": "daily",
                    "time_of_day": "00:15",
                    "weekdays": [],
                },
                {
                    "tab": "playback",
                    "enabled": True,
                    "schedule_type": "weekly",
                    "time_of_day": "01:30",
                    "weekdays": [1, 3],
                },
            ],
        )
    scheduler.configure()

    assert "recommendation-refresh:daily" not in fake_background.jobs
    assert "daily-recommendation-startup" not in fake_background.jobs
    assert "recommendation-refresh:playback" in fake_background.jobs
    playback_job = fake_background.jobs["recommendation-refresh:playback"]
    assert playback_job["args"] == ["playback"]
    assert playback_job["trigger"].fields[4].__str__() == "1,3"  # day_of_week


def test_run_tab_job_refreshes_tab_filters_and_records_result(monkeypatch) -> None:
    monkeypatch.setattr(scheduler_module, "get_session_factory", lambda: TestingSessionLocal)
    calls: list[dict] = []

    def fake_refresh(_db, **kwargs):
        calls.append(kwargs)
        return {"count": 2, "pages_fetched": 1, "last_refreshed_at": "now"}

    monkeypatch.setattr(scheduler_module, "refresh_ranking_recommendations", fake_refresh)
    with TestingSessionLocal() as db:
        refresh_schedules.update_refresh_schedules(
            db,
            [
                {
                    "tab": "playback",
                    "enabled": True,
                    "schedule_type": "daily",
                    "time_of_day": "01:00",
                    "weekdays": [],
                },
                {
                    "tab": "top250",
                    "enabled": True,
                    "schedule_type": "daily",
                    "time_of_day": "02:00",
                    "weekdays": [],
                },
                {
                    "tab": "ranking",
                    "enabled": True,
                    "schedule_type": "daily",
                    "time_of_day": "01:30",
                    "weekdays": [],
                },
            ],
        )
        db.add(
            RecommendationRankingItem(
                tab="top250",
                filter_key="year:2025",
                source_key="https://javdb.com/v/top",
                source_url="https://javdb.com/v/top",
                code="TOP-001",
                title="TOP-001",
                cover="",
                position=1,
                refreshed_at=datetime.now(TZ),
            )
        )
        db.commit()

    scheduler = DailyRecommendationScheduler()
    result = scheduler.run_tab_job("playback")
    assert result is not None
    assert [call["period"] for call in calls] == ["daily", "weekly", "monthly"]
    assert all(call["tab"] == "playback" for call in calls)
    with TestingSessionLocal() as db:
        schedule = db.scalar(
            select(RecommendationRefreshSchedule).where(
                RecommendationRefreshSchedule.tab == "playback"
            )
        )
        assert schedule is not None
        assert schedule.last_status == "success"
        assert schedule.last_run_at is not None
        assert "3" in (schedule.last_message or "")

    calls.clear()
    scheduler.run_tab_job("top250")
    assert calls == [
        {"tab": "top250", "wait_for_lock": True, "wait_seconds": 30},
        {"tab": "top250", "year": 2025, "wait_for_lock": True, "wait_seconds": 30},
    ]

    calls.clear()
    scheduler.run_tab_job("ranking")
    assert len(calls) == 12
    assert {call["category"] for call in calls} == {
        "censored",
        "uncensored",
        "western",
        "fc2",
    }
    assert {call["period"] for call in calls} == {"daily", "weekly", "monthly"}


def test_run_tab_job_refreshes_daily_homepage_and_records_failure(monkeypatch) -> None:
    monkeypatch.setattr(scheduler_module, "get_session_factory", lambda: TestingSessionLocal)
    monkeypatch.setattr(scheduler_module, "local_today", lambda: datetime(2026, 12, 20, tzinfo=TZ).date())
    monkeypatch.setattr(
        scheduler_module,
        "rollover_recommendations",
        lambda db, **kwargs: {"transformed": 0, "deactivated": 0},
    )
    monkeypatch.setattr(scheduler_module, "prune_daily_recommendations", lambda db, **kwargs: 0)
    monkeypatch.setattr(
        scheduler_module,
        "refresh_daily_recommendations",
        lambda db, **kwargs: {"count": 9, "pages_fetched": 2},
    )
    scheduler = DailyRecommendationScheduler()
    result = scheduler.run_tab_job("daily")
    assert result == {"count": 9, "pages_fetched": 2}
    with TestingSessionLocal() as db:
        schedule = db.scalar(
            select(RecommendationRefreshSchedule).where(
                RecommendationRefreshSchedule.tab == "daily"
            )
        )
        assert schedule is not None
        assert schedule.last_status == "success"
        assert "9" in (schedule.last_message or "")

    def fail_daily(_db, **kwargs):
        raise scheduler_module.RecommendationFetchError("cookie 已失效")

    monkeypatch.setattr(scheduler_module, "refresh_daily_recommendations", fail_daily)
    scheduler.run_tab_job("daily")
    with TestingSessionLocal() as db:
        schedule = db.scalar(
            select(RecommendationRefreshSchedule).where(
                RecommendationRefreshSchedule.tab == "daily"
            )
        )
        assert schedule is not None
        assert schedule.last_status == "failed"
        assert "cookie 已失效" in (schedule.last_message or "")
