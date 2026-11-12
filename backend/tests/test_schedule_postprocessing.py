from decimal import Decimal


def test_rules_match_all_conditions_and_exclude_missing_scores():
    from backend.app.modules.crawler.schedules.postprocessing import filter_movies
    from shared.database.models.content import Movie, MovieMagnet
    from backend.app.modules.crawler.schedules.schemas import PostprocessConfig
    movie = Movie(code="AB-001", rating=Decimal('4.2'), storage_summary={"storage_status": "not_stored"})
    movie.magnets = [MovieMagnet(magnet_url="magnet:?xt=a", has_chinese_sub=True, tags=["破解"])]
    rules = PostprocessConfig(min_rating=4, require_chinese_sub=True, magnet_type="cracked")
    assert filter_movies([movie], rules) == [movie]
    movie.rating = None
    assert filter_movies([movie], rules) == []
    movie.rating = Decimal('4.2')
    movie.storage_summary = {"storage_status": "stored"}
    assert filter_movies([movie], rules) == []


def test_invalid_rules_are_rejected():
    import pytest
    from pydantic import ValidationError
    from backend.app.modules.crawler.schedules.schemas import PostprocessConfig
    for values in ({"min_rating": 6}, {"max_actors": -1}, {"max_actors": 1.5}, {"magnet_type": "random"}, {"flow": "unknown"}):
        with pytest.raises(ValidationError):
            PostprocessConfig(**values)


def test_max_actor_limit_includes_boundary_and_can_be_unset():
    from backend.app.modules.crawler.schedules.postprocessing import filter_movies
    from shared.database.models.content import Movie
    from backend.app.modules.crawler.schedules.schemas import PostprocessConfig
    movie = Movie(code="AB-002", actors=["A", "B"], storage_summary={"storage_status": "not_stored"})
    assert filter_movies([movie], PostprocessConfig(max_actors=2)) == [movie]
    assert filter_movies([movie], PostprocessConfig(max_actors=1)) == []
    assert filter_movies([movie], PostprocessConfig(max_actors=None)) == [movie]


def _batch(db, user):
    from datetime import datetime
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawler_schedule import CrawlerSchedule, CrawlerScheduleRun, CrawlerScheduleRunCrawlRun
    from shared.database.models.content import Movie, MovieMagnet
    tasks = [CrawlTask(owner_id=user.id, name=f'Task {i}', storage_location='A') for i in range(2)]
    schedule = CrawlerSchedule(owner_id=user.id, name='Batch', schedule_type='daily', time_of_day='03:00',
        auto_storage_enabled=True, storage_mode='single', selected_storage_location='A', tasks=tasks)
    db.add(schedule)
    db.flush()
    movies = []
    for i, actors in enumerate((["A"], ["A", "B"], ["A"], ["A"])):
        movie = Movie(code=f'AB-{i:03}', rating=Decimal('4.5'), actors=actors,
                      storage_summary={"storage_status": "not_stored"}, source_task_ids=[str(tasks[0].id)])
        movie.magnets = [MovieMagnet(dedupe_key='one', magnet_url=f'magnet:?xt={i}', has_chinese_sub=True)]
        db.add(movie)
        movies.append(movie)
    db.flush()
    history = CrawlerScheduleRun(schedule_id=schedule.id, owner_id=user.id, status='running',
        triggered_at=datetime.now(), trigger_type='scheduled', storage_status='pending',
        workflow_snapshot={"enabled": True, "rules": {"min_rating": 4, "max_actors": 1, "flow": "storage"},
                           "storage_mode": "single", "selected_storage_location": "A"})
    db.add(history)
    db.flush()
    runs = []
    for task in tasks:
        run = CrawlRun(task_id=task.id, task_name=task.name, status='completed', crawl_mode='incremental',
                       schedule_id=schedule.id, schedule_run_id=history.id)
        db.add(run)
        db.flush()
        db.add(CrawlerScheduleRunCrawlRun(schedule_run_id=history.id, crawl_run_id=run.id, task_id=task.id))
        for movie, status in ((movies[0], 'saved'), (movies[1], 'saved'), (movies[2], 'failed')):
            db.add(CrawlRunDetailTask(run_id=run.id, source_url='https://example', status=status,
                                     created_at=datetime.now(), movie_id=movie.id))
        runs.append(run)
    db.commit()
    return history, schedule, movies, runs


def test_batch_uses_run_snapshot_and_only_its_saved_movies(db_session, test_user):
    from backend.app.modules.crawler.schedules.storage import process_schedule_run_completion
    from backend.app.models.storage_task import StorageMainTask
    history, schedule, movies, runs = _batch(db_session, test_user)
    schedule.postprocess_config = {"max_actors": 10, "flow": "scrape"}
    schedule.auto_storage_enabled = False
    db_session.commit()
    process_schedule_run_completion(db_session, runs[0])
    task = db_session.query(StorageMainTask).one()
    assert [sub.movie_id for sub in task.subtasks] == [movies[0].id]
    assert task.config_snapshot['media_workflow']['flow'] == 'storage'
    assert history.result['postprocessing'] == {"candidate_count": 2, "matched_count": 1,
        "excluded_count": 1, "rules": {"only_unstored": True, "min_rating": 4.0, "max_actors": 1,
                                      "require_chinese_sub": False, "magnet_type": None, "flow": "storage"}}
    process_schedule_run_completion(db_session, runs[1])
    assert db_session.query(StorageMainTask).count() == 1


def test_no_matching_movies_is_recorded_as_skipped(db_session, test_user):
    from backend.app.modules.crawler.schedules.storage import process_schedule_run_completion
    from backend.app.models.storage_task import StorageMainTask
    history, _, _, runs = _batch(db_session, test_user)
    history.workflow_snapshot = {**history.workflow_snapshot, 'rules': {'max_actors': 0}}
    db_session.commit()
    process_schedule_run_completion(db_session, runs[0])
    assert history.storage_status == 'skipped'
    assert history.result['postprocessing']['matched_count'] == 0
    assert db_session.query(StorageMainTask).count() == 0


def test_waits_for_dispatch_to_finish_before_processing_early_completed_runs(db_session, test_user):
    from backend.app.modules.crawler.schedules.storage import process_schedule_run_completion
    from backend.app.models.storage_task import StorageMainTask
    history, _, _, runs = _batch(db_session, test_user)
    history.workflow_snapshot = {**history.workflow_snapshot, 'dispatch_complete': False}
    db_session.commit()
    process_schedule_run_completion(db_session, runs[0])
    assert history.storage_status == 'pending'
    assert db_session.query(StorageMainTask).count() == 0


def test_strm_only_job_retry_keeps_scraping_disabled(db_session, test_user, monkeypatch):
    from backend.app.modules.scraping.linkage.service import create_job, retry_job
    from backend.app.modules.scraping.config import ScrapingConfigService
    cfg = {'base_url': 'http://strm', 'api_key': 'secret', 'auto_scrape_enabled': False}
    job = create_job(db_session, test_user.id, cfg, movie_ids=[])
    job.status, job.step = 'failed', 'generate_sent'
    db_session.commit()
    monkeypatch.setattr(ScrapingConfigService, 'get_raw_config', lambda self: {'base_url': 'http://strm', 'api_key': 'new'})
    retry_job(db_session, job.id, test_user.id)
    assert job.config_snapshot['auto_scrape_enabled'] is False
    assert 'api_key' not in job.config_snapshot


def test_deleted_schedule_history_cannot_strand_pending_storage(db_session, test_user, monkeypatch):
    from backend.app.modules.crawler.schedules import storage
    from backend.app.models.storage_task import StorageMainTask
    task = StorageMainTask(alias='orphan', display_name='orphan', source='crawler_schedule',
                           storage_mode='single', status='queued', created_by=test_user.id)
    db_session.add(task)
    db_session.commit()
    calls = []
    class Runtime:
        def ensure_main_task_queued(self, task_id):
            calls.append(task_id)
    monkeypatch.setattr(storage, 'StorageRuntimeState', lambda client: Runtime())
    monkeypatch.setattr(storage, 'get_redis', lambda: object())
    monkeypatch.setattr('backend.app.modules.storage.worker.runner.ensure_storage_worker_started', lambda *args: None)
    storage.dispatch_pending_schedule_storage(db_session)
    assert calls == [str(task.id)]


def test_only_storage_and_strm_presets_are_respected(db_session, test_user):
    from datetime import datetime, timezone
    from backend.app.modules.crawler.schedules.storage import process_schedule_run_completion
    from backend.app.modules.scraping.linkage.service import register_storage_completion
    from backend.app.models.storage_task import StorageMainTask
    history, _, _, runs = _batch(db_session, test_user)
    process_schedule_run_completion(db_session, runs[0])
    task = db_session.query(StorageMainTask).one()
    for child in task.subtasks:
        child.status, child.finished_at = 'completed', datetime.now(timezone.utc)
    cfg = {'base_url': 'http://strm', 'api_key': 'key', 'directory_id': 1}
    assert register_storage_completion(db_session, task, cfg) is None
    task.config_snapshot = {**task.config_snapshot, 'media_workflow': {'flow': 'strm'}}
    job = register_storage_completion(db_session, task, cfg)
    assert job.config_snapshot['auto_scrape_enabled'] is False


def test_atomic_creation_failure_leaves_no_storage_task(db_session, test_user, monkeypatch):
    from backend.app.modules.crawler.schedules import storage
    from backend.app.models.storage_task import StorageMainTask
    history, _, _, runs = _batch(db_session, test_user)
    original = storage.StorageTaskService.create_schedule_push
    def fail_after_create(self, **kwargs):
        original(self, **kwargs)
        raise RuntimeError('failed before association')
    monkeypatch.setattr(storage.StorageTaskService, 'create_schedule_push', fail_after_create)
    storage.process_schedule_run_completion(db_session, runs[0])
    assert history.storage_status == 'failed'
    assert db_session.query(StorageMainTask).count() == 0


def test_duplicate_queue_delivery_does_not_rerun_completed_storage(db_session, test_user, monkeypatch):
    from backend.app.modules.storage.worker.task_processor import process_main_task
    from backend.app.models.storage_task import StorageMainTask
    from backend.tests.conftest import TestingSessionLocal
    task = StorageMainTask(alias='done', display_name='done', source='crawler_schedule',
                           storage_mode='single', status='completed', created_by=test_user.id)
    db_session.add(task)
    db_session.commit()
    monkeypatch.setattr('shared.database.session.get_session_factory', lambda: TestingSessionLocal)
    assert process_main_task(object(), object(), object(), str(task.id)) is False
    db_session.refresh(task)
    assert task.status == 'completed'


def test_unstarted_schedule_storage_survives_restart_for_redispatch(db_session, test_user):
    from backend.app.models.storage_task import StorageMainTask
    from backend.app.modules.storage.worker.runner import cleanup_interrupted_storage_tasks
    scheduled = StorageMainTask(alias='scheduled', display_name='scheduled', source='crawler_schedule',
                                storage_mode='single', status='queued', created_by=test_user.id)
    regular = StorageMainTask(alias='regular', display_name='regular', source='single',
                              storage_mode='single', status='queued', created_by=test_user.id)
    db_session.add_all([scheduled, regular])
    db_session.commit()
    class Runtime:
        def cleanup_runtime(self):
            pass
    assert cleanup_interrupted_storage_tasks(db_session, Runtime()) == 1
    assert scheduled.status == 'queued'
    assert regular.status == 'stopped'
