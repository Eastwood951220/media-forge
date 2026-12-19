from backend.app.modules.scraping.config import ScrapingConfigService
from backend.app.modules.jellyfin.client import JellyfinError


def test_jellyfin_api_requires_authentication(client) -> None:
    assert client.get("/api/jellyfin/libraries").status_code == 401


def test_watch_sync_reports_jellyfin_failure_as_bad_gateway(client, auth_headers, monkeypatch) -> None:
    class UnavailableClient:
        def get_root_user_id(self):
            raise JellyfinError("Jellyfin HTTP 503")

    monkeypatch.setattr("backend.app.modules.jellyfin.router.configured_client", lambda: UnavailableClient())
    response = client.post("/api/jellyfin/watch/sync", headers=auth_headers)
    assert response.status_code == 502


def test_jellyfin_config_masks_key_and_preserves_it_on_empty_update(tmp_path) -> None:
    service = ScrapingConfigService(tmp_path / "scraping.conf")
    saved = service.update_config({
        "jellyfin_base_url": "http://jellyfin:8096/",
        "jellyfin_api_key": "secret-key-1234",
        "jellyfin_auto_refresh_enabled": True,
        "jellyfin_watch_sync_enabled": True,
        "jellyfin_watch_sync_schedule_type": "weekly",
        "jellyfin_watch_sync_time_of_day": "03:15",
        "jellyfin_watch_sync_weekdays": [0, 3],
    })
    assert saved["jellyfin_base_url"] == "http://jellyfin:8096"
    assert saved["jellyfin_api_key"] != "secret-key-1234"
    assert saved["jellyfin_api_key_configured"] is True
    assert service.get_raw_config()["jellyfin_api_key"] == "secret-key-1234"
    service.update_config({"jellyfin_api_key": ""})
    assert service.get_raw_config()["jellyfin_api_key"] == "secret-key-1234"


def test_jellyfin_config_rejects_invalid_schedule_and_url(tmp_path) -> None:
    service = ScrapingConfigService(tmp_path / "scraping.conf")
    for update in (
        {"jellyfin_base_url": "ftp://server"},
        {"jellyfin_watch_sync_enabled": True, "jellyfin_watch_sync_schedule_type": "weekly", "jellyfin_watch_sync_weekdays": []},
        {"jellyfin_watch_sync_time_of_day": "25:90"},
    ):
        try:
            service.update_config(update)
        except (ValueError, TypeError):
            pass
        else:
            raise AssertionError(f"Accepted invalid Jellyfin settings: {update}")


def test_refresh_libraries_updates_movie_and_crawler_task_membership_without_watch_sync(
    client, auth_headers, db_session, test_user, monkeypatch
):
    from backend.app.models.crawl_task import CrawlTask
    from shared.database.models.content import Movie
    from backend.app.models.jellyfin_sync import JellyfinSyncState

    task = CrawlTask(name="Test task", storage_location="actor", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(code="TEST-123", source_name="Test", source_task_ids=[task.id],
                  scraping_folder="/media/actor/TEST-123", jellyfin_watch_status="played")
    db_session.add(movie)
    db_session.add(JellyfinSyncState(id=1, status="success", config_fingerprint="old-config"))
    db_session.commit()

    calls = []
    config = {"media_root": "/media", "scrape_root": "/not-mounted",
              "jellyfin_base_url": "http://test", "jellyfin_api_key": "test"}
    monkeypatch.setattr(ScrapingConfigService, "get_raw_config", lambda _: config)

    class FakeClient:
        def get_virtual_folders(self):
            return [{"ItemId": "lib", "Name": "影片库", "Locations": ["/media"]}]

        def refresh_item(self, item_id):
            calls.append(("refresh", item_id))

        def get_root_user_id(self):
            return "root"

        def get_items(self, user_id, start, limit):
            calls.append(("items", user_id))
            return {"Items": [{"Id": "movie", "Path": "/media/actor/TEST-123/TEST-123.strm",
                               "UserData": {"Played": False}}], "TotalRecordCount": 1}

    monkeypatch.setattr("backend.app.modules.jellyfin.router.configured_client", lambda: FakeClient())
    response = client.post("/api/jellyfin/libraries/refresh", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["data"]["membership"]["matched_count"] == 1
    assert calls == [("refresh", "lib"), ("items", "root")]
    db_session.refresh(movie)
    assert movie.jellyfin_library_id == "lib"
    assert movie.jellyfin_watch_status == "played"
    assert db_session.get(JellyfinSyncState, 1).config_fingerprint == "old-config"
    movie_rows = client.get("/api/content/movies", headers=auth_headers, params={"jellyfin_library_id": "lib"}).json()
    assert movie_rows["total"] == 1
    assert movie_rows["rows"][0]["jellyfin_watch_status"] is None
    tasks = client.get("/api/crawler/tasks", headers=auth_headers, params={"jellyfin_library_id": "lib"}).json()
    assert tasks["data"]["rows"][0]["jellyfin_libraries"] == [{"id": "lib", "name": "影片库"}]
