from datetime import datetime, timezone, timedelta
import uuid

import pytest


def config(root):
    return {"base_url": "http://strm", "api_key": "top-secret", "directory_id": 1,
            "scrape_root": str(root), "media_root": "/media", "metatube_url": "http://meta",
            "metadata_sources": ["metatube:FANZA"], "jellyfin_auto_refresh_enabled": False}


def test_create_job_persists_nonsecret_settings_and_owner(db_session, admin_user, tmp_path):
    from backend.app.modules.scraping.linkage.service import create_job, serialize_job
    job = create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    db_session.commit()
    assert job.created_by == admin_user.id
    assert job.step == "generate"
    assert "api_key" not in job.config_snapshot
    assert "top-secret" not in str(serialize_job(job))


def test_generation_checkpoints_before_external_call_and_failure_keeps_step(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.models.media_linkage import MediaLinkageJob
    from backend.app.modules.scraping.strm import StrmRunResult
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    monkeypatch.setattr(stages, "storage_idle", lambda db: True)
    def generate(cfg):
        db_session.expire_all()
        assert db_session.get(MediaLinkageJob, job.id).step == "generate_sent"
        return StrmRunResult(False, None, "top-secret connection failed")
    monkeypatch.setattr(stages, "run_strm_generation", generate)
    stages.advance_job(db_session, job)
    assert job.status == "failed"
    assert job.step == "generate_sent"
    assert "top-secret" not in job.error_message


def test_stable_file_polling_survives_session_restart(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    job.step = "wait_files"
    job.context = {"before": {}, "previous": {}, "changed": [], "quiet": 0, "polls": 0}
    db_session.commit()
    folder = tmp_path / "AB-001"
    folder.mkdir()
    path = folder / "AB-001.strm"
    path.write_text("https://video")
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    for _ in range(7):
        db_session.expire_all()
        stages.advance_job(db_session, job)
    assert job.step == "scan"
    assert str(path) in job.context["changed"]


def test_recovery_does_not_resend_uncertain_strm_request(db_session, admin_user, tmp_path):
    from backend.app.modules.scraping.linkage.service import create_job, recover_jobs
    job = create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    job.step = "generate_sent"
    job.status = "running"
    db_session.commit()
    recover_jobs(db_session)
    assert job.status == "failed"
    assert "确认" in job.error_message


def test_retry_keeps_completed_stages_and_rejects_other_owner(db_session, admin_user, other_user, tmp_path):
    from backend.app.modules.scraping.linkage.service import create_job, retry_job
    job = create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    job.step = "refresh"
    job.status = "failed"
    db_session.commit()
    with pytest.raises(LookupError):
        retry_job(db_session, job.id, other_user.id)
    retry_job(db_session, job.id, admin_user.id)
    assert job.step == "refresh"
    assert job.status == "queued"


def _movie(db, code="AB-001"):
    from shared.database.models.content import Movie
    movie = Movie(code=code, source_name=code, storage_summary={"storage_status": "stored"})
    db.add(movie)
    db.flush()
    return movie


def test_scraping_creation_is_atomic_and_does_not_repeat_after_restart(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.models.scraping_task import ScrapingTask
    movie = _movie(db_session)
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[movie.id])
    job.step = "create_scrape"
    job.context = {"folders": {str(movie.id): "/media/AB-001"}}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    assert job.step == "scrape"
    task = db_session.query(ScrapingTask).one()
    assert task.linkage_job_id == job.id
    assert task.config_snapshot["linkage_folders"][str(movie.id)] == "/media/AB-001"
    service.recover_jobs(db_session)
    assert db_session.query(ScrapingTask).count() == 1
    assert job.context["scraping_task_ids"] == [str(task.id)]


def test_failed_creation_rolls_back_all_child_tasks(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.models.scraping_task import ScrapingTask
    first = _movie(db_session)
    second = _movie(db_session, "B-002")
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[first.id, second.id])
    job.step = "create_scrape"
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    monkeypatch.setattr(stages, "MAX_TASK_ITEMS", 1)
    original = stages.ScrapingTaskService.create_task
    calls = []
    def create(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise ValueError("second batch failed")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(stages.ScrapingTaskService, "create_task", create)
    stages.advance_job(db_session, job)
    assert job.status == "failed"
    assert job.step == "create_scrape"
    assert db_session.query(ScrapingTask).count() == 0


def test_partial_scraping_retry_preserves_successful_items(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.models.scraping_task import ScrapingTask
    first, second = _movie(db_session), _movie(db_session, "B-002")
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[first.id, second.id])
    job.step = "create_scrape"
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    task = db_session.query(ScrapingTask).one()
    task.items[0].status, task.items[1].status = "success", "failed"
    task.status = "partial_failed"
    db_session.commit()
    stages.advance_job(db_session, job)
    assert job.status == "failed"
    service.retry_job(db_session, job.id, admin_user.id)
    assert [item.status for item in task.items] == ["success", "pending"]
    assert task.status == "queued"


def test_wait_timeout_is_failed_and_retry_restarts_poll_budget(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    job.step = "wait_files"
    job.context = {"polls": stages.MAX_POLLS - 1}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    assert job.status == "failed"
    assert "超时" in job.error_message
    service.retry_job(db_session, job.id, admin_user.id)
    assert job.context["polls"] == 0
    assert job.step == "wait_files"


def test_worker_recovery_preserves_succeeded_items_in_linked_tasks(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.models.scraping_task import ScrapingTask
    movie = _movie(db_session)
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[movie.id])
    job.step = "create_scrape"
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    task = db_session.query(ScrapingTask).one()
    task.status, task.items[0].status = "running", "running"
    job.status = "running"
    db_session.commit()
    service.recover_jobs(db_session)
    assert job.status == "queued"
    assert task.status == "queued"
    assert task.items[0].status == "pending"


def test_partial_jellyfin_refresh_does_not_mark_success(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.modules.jellyfin.refresh import LibraryRefreshResult
    cfg = {**config(tmp_path), "jellyfin_auto_refresh_enabled": True}
    job = service.create_job(db_session, admin_user.id, cfg, movie_ids=[])
    job.step = "refresh"
    job.context = {"changed": [str(tmp_path / "a.strm")]}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: cfg)
    monkeypatch.setattr(stages, "refresh_libraries_for_paths", lambda *args: [
        LibraryRefreshResult("a", "A", True), LibraryRefreshResult("b", "B", False, "failed"),
    ])
    stages.advance_job(db_session, job)
    assert job.status == "failed"
    assert job.step == "refresh"


def test_job_api_is_owner_scoped(client, db_session, test_user, other_user, auth_headers, tmp_path):
    from backend.app.modules.scraping.linkage.service import create_job
    own = create_job(db_session, test_user.id, config(tmp_path), movie_ids=[])
    other = create_job(db_session, other_user.id, config(tmp_path), movie_ids=[])
    db_session.commit()
    response = client.get("/api/scraping/linkage", headers=auth_headers)
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["data"]["rows"]] == [str(own.id)]
    assert client.get(f"/api/scraping/linkage/{other.id}", headers=auth_headers).status_code == 404
    assert client.post(f"/api/scraping/linkage/{other.id}/retry", headers=auth_headers).status_code == 404
    assert "top-secret" not in response.text


def test_manual_generation_is_queued_not_executed_inline(client, db_session, test_user, auth_headers, tmp_path, monkeypatch):
    from backend.app.modules.scraping import router
    from backend.app.models.media_linkage import MediaLinkageJob
    monkeypatch.setattr(router.ScrapingConfigService, "get_raw_config", lambda self: config(tmp_path))
    response = client.post("/api/scraping/strm/run", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["success"]
    assert db_session.get(MediaLinkageJob, uuid.UUID(data["job_id"])).status == "queued"


def test_indexed_movie_without_storage_task_history_is_selected_after_manual_scan(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    movie = _movie(db_session)
    folder = tmp_path / "AB-001"
    folder.mkdir()
    path = folder / "AB-001.strm"
    path.write_text("https://video")
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[])
    job.step = "scan"
    job.context = {"changed": [str(path)]}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    assert job.movie_ids == [str(movie.id)]
    assert job.context["folders"][str(movie.id)] == "/media/AB-001"


def test_linked_child_cannot_be_retried_as_independent_work(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.modules.scraping.tasks.service import ScrapingTaskService
    from backend.app.models.scraping_task import ScrapingTask
    movie = _movie(db_session)
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[movie.id])
    job.step = "create_scrape"
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    task = db_session.query(ScrapingTask).one()
    task.status = "failed"
    db_session.commit()
    with pytest.raises(ValueError, match="联动执行记录"):
        ScrapingTaskService(db_session).retry_task(task.id, admin_user.id, config=config(tmp_path))


def test_existing_target_strm_is_accepted_even_without_new_changes(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    movie = _movie(db_session)
    folder = tmp_path / "AB-001"
    folder.mkdir()
    path = folder / "AB-001.strm"
    path.write_text("https://video")
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[movie.id])
    job.step = "wait_files"
    job.context = {"before": stages._snapshot(str(tmp_path)), "previous": {}, "polls": 0}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    for _ in range(7):
        stages.advance_job(db_session, job)
    assert job.step == "scan"
    assert job.context["changed"] == [str(path)]


@pytest.fixture(autouse=True)
def local_realtime_only(monkeypatch):
    from backend.app.modules.realtime.bus import event_bus
    monkeypatch.setattr(event_bus, "_publish_redis", lambda event: None)


def test_deleting_source_reference_does_not_expand_automatic_job_scope(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    first, second = _movie(db_session), _movie(db_session, "BC-002")
    paths = []
    for name in ("AB-001", "BC-002"):
        folder = tmp_path / name
        folder.mkdir()
        path = folder / f"{name}.strm"
        path.write_text("https://video")
        paths.append(str(path))
    job = service.create_job(db_session, admin_user.id, config(tmp_path), movie_ids=[first.id],
                             source_key="immutable-storage-completion")
    job.step = "scan"
    job.context = {"changed": paths}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: config(tmp_path))
    stages.advance_job(db_session, job)
    assert job.movie_ids == [str(first.id)]
    assert service.serialize_job(job)["source"] == "storage"


def test_automatic_generation_waits_a_full_idle_interval_and_restarts_on_storage_activity(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.modules.scraping.strm import StrmRunResult
    cfg = {**config(tmp_path), "trigger_delay_seconds": 30}
    job = service.create_job(db_session, admin_user.id, cfg, movie_ids=[], source_key="auto-idle")
    db_session.commit()
    clock = [datetime.now(timezone.utc)]
    monkeypatch.setattr(stages, "now", lambda: clock[0])
    monkeypatch.setattr(stages, "current_config", lambda: cfg)
    monkeypatch.setattr(stages, "storage_idle", lambda db: True)
    calls = []
    monkeypatch.setattr(stages, "run_strm_generation", lambda cfg: (calls.append(1) or StrmRunResult(True, 200, "ok")))
    stages.advance_job(db_session, job)
    assert not calls
    clock[0] += timedelta(seconds=20)
    service.reset_idle_waits(db_session)
    db_session.commit()
    stages.advance_job(db_session, job)
    clock[0] += timedelta(seconds=29)
    stages.advance_job(db_session, job)
    assert not calls
    clock[0] += timedelta(seconds=1)
    stages.advance_job(db_session, job)
    assert calls == [1]
    assert job.step == "wait_files"


def test_complete_linkage_scrapes_before_refreshing_jellyfin(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.linkage import service, stages
    from backend.app.modules.scraping.tasks import worker
    from backend.app.models.scraping_task import ScrapingTask
    from backend.app.modules.scraping.strm import StrmRunResult
    from backend.app.modules.jellyfin.refresh import LibraryRefreshResult
    movie = _movie(db_session)
    cfg = {**config(tmp_path), "jellyfin_auto_refresh_enabled": True}
    job = service.create_job(db_session, admin_user.id, cfg, movie_ids=[movie.id], source_key="full-flow")
    job.context = {"idle_ready_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
    db_session.commit()
    monkeypatch.setattr(stages, "current_config", lambda: cfg)
    monkeypatch.setattr(stages, "storage_idle", lambda db: True)
    monkeypatch.setattr(stages, "run_strm_generation", lambda cfg: StrmRunResult(True, 200, "accepted"))
    stages.advance_job(db_session, job)
    assert job.step == "wait_files"
    folder = tmp_path / "AB-001"
    folder.mkdir()
    path = folder / "AB-001.strm"
    path.write_text("https://video")
    for _ in range(7):
        stages.advance_job(db_session, job)
    assert job.step == "scan"
    stages.advance_job(db_session, job)
    stages.advance_job(db_session, job)
    assert job.step == "scrape"
    order = []
    def scrape(task_id):
        task = db_session.get(ScrapingTask, task_id)
        assert task.linkage_job_id == job.id
        task.status = "success"
        task.items[0].status = "success"
        order.append("scrape")
        db_session.commit()
    def refresh(config, paths):
        assert order == ["scrape"]
        assert path in paths
        order.append("refresh")
        return [LibraryRefreshResult("library", "Movies", True)]
    monkeypatch.setattr(worker, "run_task", scrape)
    monkeypatch.setattr(stages, "refresh_libraries_for_paths", refresh)
    stages.advance_job(db_session, job)
    stages.advance_job(db_session, job)
    stages.advance_job(db_session, job)
    assert job.status == "success"
    assert job.step == "done"
    assert order == ["scrape", "refresh"]


def test_linked_scrape_writes_to_persisted_folder_not_first_storage_location(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.scraping.tasks import item_runner
    from backend.app.modules.scraping.tasks.service import ScrapingTaskService
    from backend.app.modules.scraping.source_types import SourceMetadata
    from backend.app.modules.scraping.images import ArtworkResult
    movie = _movie(db_session)
    movie.storage_summary = {"storage_status": "stored", "locations": [
        {"target_folder": "/media/first/AB-001"}, {"target_folder": "/media/second/AB-001"},
    ]}
    first, second = tmp_path / "first" / "AB-001", tmp_path / "second" / "AB-001"
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    (second / "AB-001.strm").write_text("https://video")
    cfg = {**config(tmp_path), "linkage_folders": {str(movie.id): "/media/second/AB-001"}}
    task = ScrapingTaskService(db_session).create_task([movie.id], admin_user.id, config=cfg)
    monkeypatch.setattr(item_runner, "fetch_by_priority", lambda *args, **kwargs: SourceMetadata(
        site_key="FANZA", cover_url="https://cover", primary_image_url="https://cover",
    ))
    def artwork(folder, metadata, **kwargs):
        (folder / "folder.jpg").write_bytes(b"fixture")
        return ArtworkResult(written=1, available={"folder.jpg"})
    monkeypatch.setattr(item_runner, "write_metatube_artwork", artwork)
    item_runner.run_item(db_session, task.items[0], config=cfg)
    assert task.items[0].status == "success"
    assert (second / "movie.nfo").exists()
    assert not (first / "movie.nfo").exists()
    assert task.items[0].folder == "/media/second/AB-001"
