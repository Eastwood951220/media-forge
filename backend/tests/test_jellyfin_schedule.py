from datetime import datetime
from zoneinfo import ZoneInfo

from backend.app.modules.jellyfin.scheduler import JellyfinWatchScheduler, build_watch_sync_trigger


def test_weekly_sync_runs_only_on_configured_weekdays() -> None:
    trigger = build_watch_sync_trigger({
        "jellyfin_watch_sync_schedule_type": "weekly",
        "jellyfin_watch_sync_time_of_day": "03:15",
        "jellyfin_watch_sync_weekdays": [0, 3],
    })
    now = datetime(2026, 10, 30, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    next_fire = trigger.get_next_fire_time(None, now)
    assert next_fire.weekday() == 0
    assert (next_fire.hour, next_fire.minute) == (3, 15)


def test_scheduler_restores_enabled_job_and_removes_disabled_job(monkeypatch) -> None:
    config = {
        "jellyfin_watch_sync_enabled": True,
        "jellyfin_watch_sync_schedule_type": "daily",
        "jellyfin_watch_sync_time_of_day": "03:00",
        "jellyfin_watch_sync_weekdays": [],
    }
    monkeypatch.setattr(
        "backend.app.modules.scraping.config.ScrapingConfigService.get_raw_config",
        lambda _self: config,
    )
    scheduler = JellyfinWatchScheduler()
    try:
        scheduler.start()
        assert scheduler.scheduler.get_job(scheduler.JOB_ID) is not None
        config["jellyfin_watch_sync_enabled"] = False
        scheduler.configure()
        assert scheduler.scheduler.get_job(scheduler.JOB_ID) is None
    finally:
        scheduler.shutdown()


def test_scheduled_sync_refreshes_libraries_before_sync(monkeypatch) -> None:
    from contextlib import nullcontext
    from backend.app.modules.jellyfin.scheduler import run_scheduled_watch_sync

    calls = []
    config = {
        "jellyfin_watch_sync_enabled": True,
        "jellyfin_base_url": "http://jellyfin",
        "jellyfin_api_key": "test",
        "media_root": "/media",
    }

    class Client:
        def __init__(self, *_args):
            pass

        def get_virtual_folders(self):
            return [
                {"ItemId": "1", "Name": "电影", "Locations": ["/media/movies"]},
                {"ItemId": "2", "Name": "其他", "Locations": ["/other"]},
            ]

        def refresh_item(self, item_id):
            calls.append(("refresh", item_id))

    monkeypatch.setattr("backend.app.modules.scraping.config.ScrapingConfigService.get_raw_config", lambda _: config)
    monkeypatch.setattr("backend.app.modules.jellyfin.client.JellyfinClient", Client)
    monkeypatch.setattr("shared.database.session.get_session_factory", lambda: lambda: nullcontext("db"))
    monkeypatch.setattr("backend.app.modules.jellyfin.sync.sync_jellyfin_watch_state",
                        lambda db, client, **kwargs: calls.append(("sync", db)))

    run_scheduled_watch_sync()

    assert calls == [("refresh", "1"), ("sync", "db")]
