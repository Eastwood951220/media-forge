from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from backend.app.models.jellyfin_sync import JellyfinSyncState
from backend.app.modules.jellyfin.sync import config_fingerprint, sync_jellyfin_library_membership
from backend.app.modules.scraping.config import ScrapingConfigService
from backend.app.modules.storage.config.service import StorageConfigService
from shared.database.models.content import Movie
from shared.integrations.storage_providers.clouddrive2.models import RemoteFile, RemoteOperationResult

SECRET = "a" * 40
ITEM = uuid4().hex
SERVER = uuid4().hex


class FakeJellyfin:
    def get_root_user_id(self):
        return "root"

    def get_virtual_folders(self):
        return [{"ItemId": "lib", "Locations": ["/media"]}]

    def get_items(self, user, start, limit):
        return {"Items": [{"Id": ITEM, "Path": "/media/actor/ABC-123/ABC-123.strm"}],
                "TotalRecordCount": 1}

    def get_server_id(self):
        return SERVER

    def item_exists(self, item_id):
        assert item_id == ITEM
        return False


class FakeProvider:
    def __init__(self):
        self.deleted = []
        self.success = True

    def find_file(self, path):
        return RemoteFile(path.rsplit("/", 1)[-1], path, 0, True)

    def delete_file(self, path):
        self.deleted.append(path)
        return RemoteOperationResult(self.success, None, [])


@pytest.fixture
def webhook(tmp_path, db_session, monkeypatch):
    config = {
        "jellyfin_base_url": "http://jellyfin:8096", "jellyfin_api_key": "key",
        "jellyfin_delete_webhook_enabled": True, "jellyfin_delete_webhook_secret": SECRET,
        "media_root": "/media", "scrape_root": str(tmp_path),
    }
    folder = tmp_path / "actor" / "ABC-123"
    folder.mkdir(parents=True)
    (folder / "ABC-123.strm").write_text("http://video")
    sibling = tmp_path / "actor" / "DEF-456"
    sibling.mkdir()
    (sibling / "DEF-456.strm").write_text("http://other-video")
    movie = Movie(code="ABC-123", source_name="ABC-123", scraping_status="scraped",
                  scraping_folder="/media/actor/ABC-123",
                  storage_summary={"storage_status": "stored", "locations": [
                      {"target_folder": "/media/actor/ABC-123", "path": "/media/actor/ABC-123/ABC-123.mp4"},
                      {"target_folder": "/media/other/ABC-123-C", "path": "/media/other/ABC-123-C/ABC-123-C.mp4"},
                  ]})
    other = Movie(code="DEF-456", scraping_folder="/media/actor/DEF-456")
    db_session.add_all([movie, other])
    db_session.commit()
    jellyfin = FakeJellyfin()
    result = sync_jellyfin_library_membership(db_session, jellyfin, fingerprint=config_fingerprint(config), delete_config=config)
    assert result.delete_bound_count == 1
    db_session.refresh(movie)
    (folder / "ABC-123.strm").unlink()
    provider = FakeProvider()
    monkeypatch.setattr(ScrapingConfigService, "get_raw_config", lambda self: config)
    monkeypatch.setattr("backend.app.modules.jellyfin.router.configured_client", lambda: jellyfin)

    @contextmanager
    def open_provider(self):
        yield {"target_folder": "/media"}, provider

    monkeypatch.setattr(StorageConfigService, "open_provider", open_provider)
    body = {"NotificationType": "ItemDeleted", "ItemType": "Movie", "ItemId": ITEM,
            "ServerId": SERVER, "UtcTimestamp": datetime.now(timezone.utc).isoformat()}
    return config, movie, folder, provider, body


def post(client, body, secret=SECRET):
    return client.post("/api/jellyfin/webhook", json=body, headers={"X-Jellyfin-Webhook-Secret": secret})


def test_exact_binding_and_delete_only_linked_variant(client, db_session, webhook):
    _, movie, _, provider, body = webhook
    assert movie.jellyfin_delete_item_id == ITEM
    response = post(client, body)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "deleted"
    assert provider.deleted == ["/media/actor/ABC-123"]
    db_session.refresh(movie)
    assert movie.storage_summary["storage_status"] == "stored"
    assert [loc["target_folder"] for loc in movie.storage_summary["locations"]] == ["/media/other/ABC-123-C"]
    assert movie.scraping_folder is None
    assert movie.jellyfin_delete_item_id is None
    assert post(client, body).status_code == 200
    assert len(provider.deleted) == 1


def test_auth_and_disabled(client, webhook):
    config, _, _, provider, body = webhook
    assert post(client, body, "wrong").status_code == 401
    config["jellyfin_delete_webhook_enabled"] = False
    assert post(client, body).status_code == 403
    assert provider.deleted == []


@pytest.mark.parametrize("condition", ["local_exists", "other_mount_missing", "unmatched", "wrong_server", "stale_config", "shared", "unsafe", "event_type"])
def test_skips_unsafe_events(client, db_session, webhook, condition):
    config, movie, folder, provider, body = webhook
    if condition == "local_exists":
        (folder / "ABC-123.strm").write_text("restored")
    elif condition == "other_mount_missing":
        (folder.parent / "DEF-456" / "DEF-456.strm").unlink()
    elif condition == "unmatched":
        body["ItemId"] = uuid4().hex
    elif condition == "wrong_server":
        body["ServerId"] = uuid4().hex
    elif condition == "stale_config":
        config["jellyfin_base_url"] = "http://changed"
    elif condition == "shared":
        db_session.add(Movie(code="XYZ-789", storage_summary={"locations": [{"target_folder": "/media/actor/ABC-123"}]}))
        db_session.commit()
    elif condition == "unsafe":
        movie.storage_summary = {"storage_status": "stored", "locations": [{"target_folder": "/media", "path": "/media/ABC-123.mp4"}]}
        db_session.commit()
    elif condition == "event_type":
        body["NotificationType"] = "PlaybackStop"
    response = post(client, body)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "skipped"
    assert provider.deleted == []


def test_cloud_failure_preserves_status(client, db_session, webhook):
    _, movie, _, provider, body = webhook
    provider.success = False
    response = post(client, body)
    assert response.status_code == 502
    db_session.refresh(movie)
    assert movie.scraping_folder == "/media/actor/ABC-123"
    assert len(movie.storage_summary["locations"]) == 2


def test_config_webhook_secret_is_masked_and_required(tmp_path):
    service = ScrapingConfigService(tmp_path / "scraping.conf")
    with pytest.raises(ValueError):
        service.update_config({"jellyfin_delete_webhook_enabled": True})
    saved = service.update_config({"jellyfin_delete_webhook_secret": SECRET})
    assert saved["jellyfin_delete_webhook_secret_configured"]
    assert SECRET not in str(saved)
    assert service.get_raw_config()["jellyfin_delete_webhook_secret"] == SECRET


def test_fuzzy_sync_never_binds_delete_id(db_session):
    movie = Movie(code="ABC-123", scraping_folder="/different/actor/ABC-123")
    db_session.add(movie)
    db_session.commit()
    sync_jellyfin_library_membership(db_session, FakeJellyfin(), fingerprint="test")
    db_session.refresh(movie)
    assert movie.jellyfin_library_id == "lib"
    assert movie.jellyfin_delete_item_id is None


def test_cloud_success_marks_last_variant_unstored(client, db_session, webhook):
    _, movie, _, provider, body = webhook
    first = movie.storage_summary["locations"][0]
    movie.storage_summary = {"storage_status": "stored", "locations": [first]}
    movie.jellyfin_watch_status = "played"
    db_session.commit()
    assert post(client, body).json()["data"]["status"] == "deleted"
    db_session.refresh(movie)
    assert movie.storage_summary["storage_status"] == "not_stored"
    assert movie.storage_summary["locations"] == []
    assert movie.jellyfin_watch_status == "not_in_library"
    assert len(provider.deleted) == 1


def test_rate_guard_after_restart(client, db_session, webhook):
    _, _, _, provider, body = webhook
    db_session.add(JellyfinSyncState(id=3, status="success", last_attempt_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    db_session.commit()
    response = post(client, body)
    assert response.json()["data"]["status"] == "skipped"
    assert "限流" in response.json()["data"]["reason"]
    assert provider.deleted == []


def test_id_is_normalized_and_ignore_supplied_cloud_path(client, webhook):
    from uuid import UUID
    _, _, _, provider, body = webhook
    body["ItemId"] = str(UUID(ITEM)).upper()
    body["Path"] = "/media"
    response = post(client, body)
    assert response.json()["data"]["status"] == "deleted"
    assert provider.deleted == ["/media/actor/ABC-123"]


def test_stale_event(client, webhook):
    from datetime import timedelta
    _, _, _, provider, body = webhook
    body["UtcTimestamp"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert post(client, body).json()["data"]["status"] == "skipped"
    assert provider.deleted == []


def test_explicit_mount_root_mapping_binds_only_full_relative_path(db_session, tmp_path):
    movie = Movie(code="ABC-123", scraping_folder="/cloud/actor/ABC-123")
    wrong = Movie(code="DEF-456", scraping_folder="/cloud/other/DEF-456")
    db_session.add_all([movie, wrong])
    db_session.commit()
    jf = FakeJellyfin()
    jf.get_items = lambda *args: {"Items": [
        {"Id": ITEM, "Path": "/media/actor/ABC-123/ABC-123.strm"},
        {"Id": uuid4().hex, "Path": "/media/different/DEF-456/DEF-456.strm"},
    ], "TotalRecordCount": 2}
    local = tmp_path / "actor" / "ABC-123"
    local.mkdir(parents=True)
    (local / "ABC-123.strm").write_text("http://video")
    wrong_strm = tmp_path / "different" / "DEF-456"
    wrong_strm.mkdir(parents=True)
    (wrong_strm / "DEF-456.strm").write_text("http://other")
    config = {"media_root": "/cloud", "jellyfin_delete_media_root": "/media",
              "scrape_root": str(tmp_path), "jellyfin_delete_webhook_enabled": True}
    sync_jellyfin_library_membership(db_session, jf, fingerprint=config_fingerprint(config), delete_config=config)
    db_session.refresh(movie)
    db_session.refresh(wrong)
    assert movie.jellyfin_delete_item_id == ITEM
    assert movie.jellyfin_delete_path == "/cloud/actor/ABC-123/ABC-123.strm"
    assert wrong.jellyfin_delete_item_id is None


def test_sync_does_not_arm_binding_for_missing_local_strm(db_session, tmp_path):
    movie = Movie(code="ABC-123", scraping_folder="/media/actor/ABC-123")
    db_session.add(movie)
    db_session.commit()
    config = {"media_root": "/media", "scrape_root": str(tmp_path), "jellyfin_delete_webhook_enabled": True}
    sync_jellyfin_library_membership(db_session, FakeJellyfin(), fingerprint=config_fingerprint(config), delete_config=config)
    db_session.refresh(movie)
    assert movie.jellyfin_delete_item_id is None
