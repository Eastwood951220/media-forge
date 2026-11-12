from http import HTTPStatus

from shared.settings_store import SettingsStore
from backend.app.models.media_linkage import MediaLinkageJob


def _auth_headers(client, admin_user) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    token = response.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _write_config(tmp_path) -> None:
    SettingsStore().write("scraping", {"base_url": "https://example.com", "api_key": "secret-key",
        "directory_id": 4, "trigger_delay_seconds": 30, "scrape_root": str(tmp_path),
        "metatube_url": "https://metatube.example", "metadata_sources": ["metatube:FANZA"]})


def test_get_and_put_scraping_config(client, admin_user, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    headers = _auth_headers(client, admin_user)

    get_response = client.get("/api/scraping/config", headers=headers)

    assert get_response.status_code == HTTPStatus.OK
    assert get_response.json()["data"] == {
        "base_url": "http://192.168.0.36:12333",
        "api_key": "",
        "api_key_configured": False,
        "directory_id": None,
        "trigger_delay_seconds": 30,
        "scrape_root": "",
        "media_root": "/media",
        "metadata_sources": ["metatube:JavBus", "metatube:FANZA"],
        "metatube_url": "",
        "metatube_token": "",
        "metatube_token_configured": False,
        "jellyfin_base_url": "",
        "jellyfin_api_key": "",
        "jellyfin_api_key_configured": False,
        "jellyfin_auto_refresh_enabled": False,
        "jellyfin_watch_sync_enabled": False,
        "jellyfin_watch_sync_schedule_type": "daily",
        "jellyfin_watch_sync_time_of_day": "03:00",
        "jellyfin_watch_sync_weekdays": [],
    }

    put_response = client.put(
        "/api/scraping/config",
        headers=headers,
        json={
            "base_url": "https://example.com/",
            "api_key": "secret-key-1234",
            "directory_id": 4,
            "trigger_delay_seconds": 45,
        },
    )

    assert put_response.status_code == HTTPStatus.OK
    data = put_response.json()["data"]
    assert data["base_url"] == "https://example.com"
    assert data["api_key"] == "************1234"
    assert data["api_key_configured"] is True
    assert SettingsStore().read("scraping")["api_key"] == "secret-key-1234"

    preserved = client.put(
        "/api/scraping/config",
        headers=headers,
        json={"api_key": "************1234", "base_url": "https://new.example.com"},
    )
    assert preserved.json()["data"]["api_key"] == "************1234"

    reordered = client.put(
        "/api/scraping/config",
        headers=headers,
        json={"scrape_root": str(tmp_path), "metatube_url": "https://metatube.example", "metadata_sources": ["metatube:FANZA", "metatube:JavBus"]},
    )
    assert reordered.status_code == HTTPStatus.OK
    assert reordered.json()["data"]["metadata_sources"] == ["metatube:FANZA", "metatube:JavBus"]
    assert reordered.json()["data"]["scrape_root"] == str(tmp_path)


def test_put_rejects_unknown_metadata_source(client, admin_user, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    headers = _auth_headers(client, admin_user)
    response = client.put(
        "/api/scraping/config",
        headers=headers,
        json={"metadata_sources": ["unknown"]},
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_metatube_providers_endpoint_returns_server_sources(client, admin_user, tmp_path, monkeypatch) -> None:
    from backend.app.modules.scraping import router

    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    SettingsStore().write("scraping", {"metatube_url": "https://metatube.example"})
    monkeypatch.setattr(router, "list_metatube_providers", lambda url: ["FANZA", "MGS"])
    response = client.get("/api/scraping/metatube/providers", headers=_auth_headers(client, admin_user))
    assert response.status_code == HTTPStatus.OK
    assert response.json()["data"] == ["FANZA", "MGS"]


def test_put_rejects_invalid_base_url(client, admin_user, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    headers = _auth_headers(client, admin_user)

    response = client.put(
        "/api/scraping/config",
        headers=headers,
        json={"base_url": "ftp://example.com"},
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_put_rejects_out_of_range_values(client, admin_user, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    headers = _auth_headers(client, admin_user)

    too_short = client.put(
        "/api/scraping/config",
        headers=headers,
        json={"trigger_delay_seconds": 5},
    )
    bad_directory = client.put(
        "/api/scraping/config",
        headers=headers,
        json={"directory_id": 0},
    )

    assert too_short.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert bad_directory.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_manual_run_rejects_missing_api_key(client, admin_user, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    headers = _auth_headers(client, admin_user)

    response = client.post("/api/scraping/strm/run", headers=headers)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    payload = response.json()
    assert payload["code"] == HTTPStatus.BAD_REQUEST
    assert "未配置 API Key" in payload["msg"]


def test_manual_run_rejects_empty_base_url(client, admin_user, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_CONFIG_DIR", str(tmp_path))
    SettingsStore().write("scraping", {"base_url": "", "api_key": "secret-key", "directory_id": 4})
    headers = _auth_headers(client, admin_user)

    response = client.post("/api/scraping/strm/run", headers=headers)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    payload = response.json()
    assert payload["code"] == HTTPStatus.BAD_REQUEST
    assert "未配置外部服务地址" in payload["msg"]


def test_manual_run_returns_persisted_queue_acceptance(client, admin_user, db_session, tmp_path) -> None:
    import uuid
    _write_config(tmp_path)
    response = client.post("/api/scraping/strm/run", headers=_auth_headers(client, admin_user))
    assert response.status_code == HTTPStatus.OK
    data = response.json()["data"]
    assert data["success"] is True
    assert data["status_code"] is None
    job = db_session.get(MediaLinkageJob, uuid.UUID(data["job_id"]))
    assert job.created_by == admin_user.id
    assert job.status == "queued"
    assert job.step == "generate"


def test_manual_run_execution_failure_is_visible_in_job_record(client, admin_user, db_session, tmp_path, monkeypatch) -> None:
    import uuid
    from backend.app.modules.scraping.linkage import stages
    from backend.app.modules.scraping.strm import StrmRunResult
    _write_config(tmp_path)
    headers = _auth_headers(client, admin_user)
    response = client.post("/api/scraping/strm/run", headers=headers)
    job = db_session.get(MediaLinkageJob, uuid.UUID(response.json()["data"]["job_id"]))
    monkeypatch.setattr(stages, "storage_idle", lambda db: True)
    monkeypatch.setattr(stages, "run_strm_generation", lambda cfg: StrmRunResult(False, 503, "HTTP 503"))
    stages.advance_job(db_session, job)
    detail = client.get(f"/api/scraping/linkage/{job.id}", headers=headers).json()["data"]
    assert detail["status"] == "failed"
    assert detail["step"] == "generate_sent"
    assert detail["error_message"] == "HTTP 503"
