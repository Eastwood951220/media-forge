"""Storage completion now registers durable linkage instead of spawning delayed HTTP calls."""
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock

import pytest

from backend.app.models.storage_task import StorageMainTask, StorageSubTask
from backend.app.models.media_linkage import MediaLinkageJob
from backend.app.modules.scraping.linkage.service import register_storage_completion
from backend.app.modules.scraping.linkage import stages
from backend.app.modules.scraping import trigger
from shared.database.models.content import Movie


def _config(tmp_path):
    return {"base_url": "https://strm.example", "api_key": "secret", "directory_id": 1,
            "trigger_delay_seconds": 30, "scrape_root": str(tmp_path), "metatube_url": "http://meta"}


def _completed_storage(db, user):
    movie = Movie(code="A-001", source_name="A-001")
    db.add(movie)
    db.flush()
    main = StorageMainTask(alias="a", display_name="a", source="single", storage_mode="single",
                           status="completed", created_by=user.id)
    db.add(main)
    db.flush()
    sub = StorageSubTask(main_task_id=main.id, movie_id=movie.id, storage_mode="single",
                         status="completed", finished_at=datetime.now(timezone.utc))
    db.add(sub)
    db.flush()
    db.refresh(main)
    return main, sub


def test_storage_completion_and_linkage_are_one_transaction(db_session, admin_user, tmp_path):
    main, _ = _completed_storage(db_session, admin_user)
    job = register_storage_completion(db_session, main, _config(tmp_path))
    assert job.source_storage_task_id == main.id
    assert job.created_by == admin_user.id
    db_session.rollback()
    assert db_session.query(MediaLinkageJob).count() == 0


def test_duplicate_completion_does_not_create_another_job(db_session, admin_user, tmp_path):
    main, _ = _completed_storage(db_session, admin_user)
    first = register_storage_completion(db_session, main, _config(tmp_path))
    second = register_storage_completion(db_session, main, _config(tmp_path))
    assert first.id == second.id
    assert db_session.query(MediaLinkageJob).count() == 1


def test_retry_with_new_completion_is_a_new_generation(db_session, admin_user, tmp_path):
    main, sub = _completed_storage(db_session, admin_user)
    first = register_storage_completion(db_session, main, _config(tmp_path))
    first.step, first.status = "done", "success"
    sub.finished_at += timedelta(minutes=1)
    second = register_storage_completion(db_session, main, _config(tmp_path))
    assert first.id != second.id


def test_failed_subtasks_are_not_automatically_scraped(db_session, admin_user, tmp_path):
    main, sub = _completed_storage(db_session, admin_user)
    sub.status = "failed"
    assert register_storage_completion(db_session, main, _config(tmp_path)) is None


def test_unconfigured_strm_does_not_register_job(db_session, admin_user, tmp_path):
    main, _ = _completed_storage(db_session, admin_user)
    assert register_storage_completion(db_session, main, {}) is None


def test_drain_callback_only_wakes_persistent_worker(monkeypatch):
    from backend.app.modules.scraping.linkage.worker import linkage_worker
    start = Mock()
    monkeypatch.setattr(linkage_worker, "start", start)
    trigger.schedule_strm_after_storage_drain(object(), is_worker_idle=lambda: True)
    start.assert_called_once()


def test_skips_when_the_database_has_pending_tasks(db_session, admin_user, monkeypatch):
    from backend.app.modules.storage.worker import runner
    from backend.app.modules.storage.runtime.redis_state import StorageRuntimeState
    db_session.add(StorageMainTask(alias="busy", display_name="busy", source="single",
                                  storage_mode="single", status="queued", created_by=admin_user.id))
    db_session.commit()
    monkeypatch.setattr(runner, "is_storage_worker_idle", lambda: True)
    monkeypatch.setattr(StorageRuntimeState, "pending_main_task_count", lambda self: 0)
    assert not stages.storage_idle(db_session)


def test_successful_subtask_commit_already_contains_recoverable_linkage(db_session, admin_user, tmp_path, monkeypatch):
    from backend.app.modules.storage.worker.task_processor import publish_main_with_recomputed_counts
    from backend.app.modules.storage.tasks.repository import StorageTaskRepository
    from backend.app.modules.scraping.config import ScrapingConfigService
    main, sub = _completed_storage(db_session, admin_user)
    main.status = "running"
    monkeypatch.setattr(ScrapingConfigService, "get_raw_config", lambda self: _config(tmp_path))
    publish_main_with_recomputed_counts(db_session, StorageTaskRepository(db_session), main, _config(tmp_path))
    db_session.expire_all()
    job = db_session.query(MediaLinkageJob).one()
    assert job.movie_ids == [str(sub.movie_id)]
    assert main.status == "running"  # A crash before finalization cannot lose the linkage intent.


def test_pending_batch_merges_later_successful_subtasks(db_session, admin_user, tmp_path):
    main, _ = _completed_storage(db_session, admin_user)
    first = register_storage_completion(db_session, main, _config(tmp_path))
    movie = Movie(code="B-002", source_name="B-002")
    db_session.add(movie)
    db_session.flush()
    db_session.add(StorageSubTask(main_task_id=main.id, movie_id=movie.id, storage_mode="single",
                                  status="completed", finished_at=datetime.now(timezone.utc)))
    db_session.flush()
    db_session.refresh(main)
    merged = register_storage_completion(db_session, main, _config(tmp_path))
    assert merged.id == first.id
    assert len(merged.movie_ids) == 2


@pytest.fixture(autouse=True)
def local_realtime_only(monkeypatch):
    from backend.app.modules.realtime.bus import event_bus
    monkeypatch.setattr(event_bus, "_publish_redis", lambda event: None)


def test_completion_signature_is_stable_after_reload_and_timezone_change(db_session, admin_user, tmp_path):
    main, sub = _completed_storage(db_session, admin_user)
    first = register_storage_completion(db_session, main, _config(tmp_path))
    first.status, first.step = "success", "done"
    db_session.commit()
    db_session.expire_all()
    assert register_storage_completion(db_session, main, _config(tmp_path)).id == first.id
    timestamp = sub.finished_at.replace(tzinfo=timezone.utc)
    sub.finished_at = timestamp.astimezone(timezone(timedelta(hours=8)))
    assert register_storage_completion(db_session, main, _config(tmp_path)).id == first.id
