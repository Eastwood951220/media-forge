from collections import deque
from concurrent.futures import ThreadPoolExecutor
import threading
import uuid

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.app.models.storage_task import StorageMainTask, StorageSubTask
from backend.app.models.user import User
from backend.app.modules.storage.worker import runner
from shared.database.models.base import Base
from shared.database.models.content import Movie


class Runtime:
    def __init__(self, ids=()):
        self.queue = deque(ids)
        self.active = set()
        self.stopped = set()
        self.lock = threading.Lock()

    def claim_next_main_task(self):
        with self.lock:
            if not self.queue:
                return None
            task_id = self.queue.popleft()
            self.active.add(task_id)
            return task_id

    def release_main_task(self, task_id):
        with self.lock:
            self.active.discard(task_id)

    def should_stop(self, task_id):
        return task_id in self.stopped


def test_runner_runs_two_mains_and_drains_only_after_both_finish(monkeypatch):
    runtime = Runtime(["a", "b", "c"])
    both_started, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    running = set()
    peak = 0
    scheduled = []

    def process(runtime, factory, config, task_id):
        nonlocal peak
        with lock:
            running.add(task_id)
            peak = max(peak, len(running))
            if len(running) == 2:
                both_started.set()
        assert release.wait(5)
        with lock:
            running.remove(task_id)

    def schedule(runtime, *, is_worker_idle):
        assert not running
        assert not runtime.active
        assert is_worker_idle()
        scheduled.append(True)

    monkeypatch.setattr(runner, "process_main_task", process)
    monkeypatch.setattr(runner, "schedule_strm_after_storage_drain", schedule)
    monkeypatch.setattr(runner, "_worker_running", True)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(runner._worker_loop, runtime, None, None)
        try:
            assert both_started.wait(2), "main tasks are still serial"
            assert not scheduled
            assert peak == 2
        finally:
            release.set()
        future.result(timeout=5)
    assert peak == 2
    assert scheduled == [True]


@pytest.fixture
def storage_database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'storage.db'}", connect_args={"check_same_thread": False, "timeout": 10})

    @event.listens_for(engine, "connect")
    def sqlite_wal(connection, record):
        connection.execute("PRAGMA journal_mode=WAL")

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr("shared.database.session.get_session_factory", lambda: factory)
    monkeypatch.setattr("backend.app.modules.scraping.config.ScrapingConfigService.get_raw_config", lambda self: {})
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    with factory() as db:
        user = User(username="storage-concurrency", hashed_password="unused", role="admin")
        db.add(user)
        db.flush()
        user_id = user.id
        db.commit()
    yield factory, user_id
    engine.dispose()


def seed_main(factory, user_id, count, *, same_movie=None):
    with factory() as db:
        main = StorageMainTask(alias="parallel", display_name="parallel", source="batch", storage_mode="single", status="queued", created_by=user_id, config_snapshot={"media_workflow": {"flow": "storage"}})
        db.add(main)
        db.flush()
        for index in range(count):
            movie = db.get(Movie, same_movie) if same_movie else Movie(code=f"ABC-{uuid.uuid4().hex}", source_name="test")
            db.add(movie)
            db.flush()
            db.add(StorageSubTask(main_task_id=main.id, movie_id=movie.id, movie_code=movie.code, movie_title="test", storage_mode="single", status="queued", step="prepare"))
        main_id = str(main.id)
        db.commit()
    return main_id


def test_two_main_tasks_share_four_subtask_slots_and_independent_sessions(storage_database, monkeypatch):
    factory, user_id = storage_database
    ids = [seed_main(factory, user_id, 6) for _ in range(2)]
    runtime = Runtime()
    entered, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    running = 0
    peak = 0
    sessions, clients, closed = [], [], []

    class Client:
        def close(self):
            closed.append(self)

    class ProviderFactory:
        def create(self, config):
            client = Client()
            clients.append(client)
            return client

    def execute(context):
        nonlocal running, peak
        with lock:
            sessions.append(context.db)
            running += 1
            peak = max(peak, running)
            if running == 4:
                entered.set()
        assert release.wait(8)
        with lock:
            running -= 1
        context.subtask.status = "completed"
        context.subtask.step = "done"

    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(runner.process_main_task, runtime, ProviderFactory(), None, main_id) for main_id in ids]
        try:
            assert entered.wait(4), "subtasks do not overlap"
            assert peak == 4
            assert len(sessions) == 4
        finally:
            release.set()
        for future in futures:
            assert future.result(timeout=10)
    assert peak == 4
    assert len({id(session) for session in sessions}) == 12
    assert len(closed) == len(clients) == 12
    with factory() as db:
        for main_id in ids:
            main = db.get(StorageMainTask, uuid.UUID(main_id))
            assert main.status == "completed"
            assert main.success_count == 6
            assert main.failed_count == 0


def test_pipeline_failed_status_is_reflected_in_main_task(storage_database, monkeypatch):
    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 1)

    def execute(context):
        context.subtask.status = "failed"
        context.subtask.error_message = "no usable magnets"

    class ProviderFactory:
        def create(self, config):
            return object()

    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    runner.process_main_task(Runtime(), ProviderFactory(), None, main_id)
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(main_id))
        assert main.status == "failed"
        assert main.failed_count == 1


def test_stop_before_claim_finalizes_queued_main_without_starting_subtasks(storage_database):
    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 2)
    with factory() as db:
        db.get(StorageMainTask, uuid.UUID(main_id)).status = "stopping"
        db.commit()
    runtime = Runtime()
    runtime.stopped.add(main_id)
    runner.process_main_task(runtime, None, None, main_id)
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(main_id))
        assert main.status == "stopped"
        assert all(sub.status == "queued" for sub in main.subtasks)


def test_stop_waits_for_four_running_subtasks_and_leaves_the_rest_queued(storage_database, monkeypatch):
    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 8)
    runtime = Runtime()
    entered, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    started = []

    def execute(context):
        with lock:
            started.append(str(context.subtask.id))
            if len(started) == 4:
                entered.set()
        assert release.wait(5)
        context.subtask.status = "completed"

    provider_factory = type("Factory", (), {"create": lambda self, config: object()})()
    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(runner.process_main_task, runtime, provider_factory, None, main_id)
        try:
            assert entered.wait(3)
            runtime.stopped.add(main_id)
            assert not future.done()
        finally:
            release.set()
        future.result(timeout=5)
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(main_id))
        assert main.status == "stopped"
        assert main.success_count == 4
        assert sum(sub.status == "queued" for sub in main.subtasks) == 4
    assert len(started) == 4


def test_exception_rolls_back_partial_state_and_closes_provider(storage_database, monkeypatch):
    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 1)
    closed = []

    class Client:
        def close(self):
            closed.append(True)

    def execute(context):
        context.subtask.result = {"uncommitted": True}
        context.db.flush()
        raise RuntimeError("pipeline broke")

    provider_factory = type("Factory", (), {"create": lambda self, config: Client()})()
    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    runner.process_main_task(Runtime(), provider_factory, None, main_id)
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(main_id))
        assert main.status == "failed"
        assert main.subtasks[0].result == {}
        assert main.subtasks[0].error_message == "pipeline broke"
    assert closed == [True]


@pytest.mark.parametrize("operation", ["restart", "retry"])
def test_restart_and_retry_commit_before_enqueuing(storage_database, monkeypatch, operation):
    from backend.app.modules.storage.tasks.service import StorageTaskService
    from types import SimpleNamespace

    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 1)
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(main_id))
        main.status = "failed"
        main.subtasks[0].status = "failed"
        sub_id = main.subtasks[0].id
        db.commit()

    class EnqueueRuntime:
        def clear_stop(self, task_id):
            pass

        def enqueue_main_task(self, task_id):
            with factory() as observer:
                main = observer.get(StorageMainTask, uuid.UUID(task_id))
                assert main.status == "queued", "worker can claim before database commit"
                assert main.subtasks[0].status == "queued"

    monkeypatch.setattr("backend.app.modules.storage.tasks.service.ensure_storage_worker_started", lambda *a: None)
    with factory() as db:
        service = StorageTaskService(db, SimpleNamespace(provider_factory=object()), EnqueueRuntime())
        if operation == "restart":
            service.restart_main_task(uuid.UUID(main_id))
        else:
            service.retry_subtask(sub_id, user_id)


def test_retry_on_completion_event_is_not_lost_in_active_main_set(storage_database, monkeypatch):
    from backend.app.modules.storage.tasks.service import StorageTaskService
    from types import SimpleNamespace

    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 1)

    class RetryRuntime(Runtime):
        def clear_stop(self, task_id):
            pass

        def enqueue_main_task(self, task_id):
            if task_id not in self.active:
                self.queue.append(task_id)

    runtime = RetryRuntime()
    runtime.active.add(main_id)
    retried = []

    def on_main_updated(main):
        if main.status == "failed" and not retried:
            retried.append(True)
            with factory() as db:
                task = db.get(StorageMainTask, uuid.UUID(main_id))
                service = StorageTaskService(db, SimpleNamespace(provider_factory=object()), runtime)
                service.retry_subtask(task.subtasks[0].id, user_id)

    def execute(context):
        context.subtask.status = "failed"

    provider_factory = type("Factory", (), {"create": lambda self, config: object()})()
    monkeypatch.setattr("backend.app.modules.storage.tasks.service.ensure_storage_worker_started", lambda *a: None)
    monkeypatch.setattr("backend.app.modules.storage.tasks.events.publish_storage_main_updated", on_main_updated)
    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    runner.process_main_task(runtime, provider_factory, None, main_id)
    assert retried == [True]
    assert list(runtime.queue) == [main_id]


def test_subtask_completion_is_committed_after_movie_sync(storage_database, monkeypatch):
    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 1)
    syncing, release = threading.Event(), threading.Event()

    def execute(context):
        context.subtask.status = "completed"
        context.publish_subtask()

    def sync(db, context):
        syncing.set()
        assert release.wait(5)

    provider_factory = type("Factory", (), {"create": lambda self, config: object()})()
    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", sync)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(runner.process_main_task, Runtime(), provider_factory, None, main_id)
        try:
            assert syncing.wait(3)
            with factory() as db:
                main = db.get(StorageMainTask, uuid.UUID(main_id))
                assert main.subtasks[0].status == "running"
        finally:
            release.set()
        future.result(timeout=5)


def test_same_movie_across_main_tasks_runs_without_overlap(storage_database, monkeypatch):
    factory, user_id = storage_database
    with factory() as db:
        movie = Movie(code="SHARED-123", source_name="shared")
        db.add(movie)
        db.commit()
        movie_id = movie.id
    ids = [seed_main(factory, user_id, 1, same_movie=movie_id) for _ in range(2)]
    entered, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    running = 0
    peak = 0
    executions = []

    def execute(context):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
            executions.append(str(context.subtask.id))
            entered.set()
        assert release.wait(5)
        context.subtask.status = "completed"
        with lock:
            running -= 1

    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    provider_factory = type("Factory", (), {"create": lambda self, config: object()})()
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(runner.process_main_task, Runtime(), provider_factory, None, main_id) for main_id in ids]
        try:
            assert entered.wait(3)
        finally:
            release.set()
        for future in futures:
            future.result(timeout=5)
    assert peak == 1
    assert len(executions) == 2


def test_runner_does_not_release_a_successful_coordinator_twice(monkeypatch):
    class StrictRuntime(Runtime):
        def release_main_task(self, task_id):
            with self.lock:
                assert task_id in self.active, "old coordinator must not release a later execution's registration"
                self.active.remove(task_id)

    runtime = StrictRuntime(["a"])

    def process(runtime, provider_factory, config_service, task_id):
        runtime.release_main_task(task_id)
        return True

    monkeypatch.setattr(runner, "process_main_task", process)
    monkeypatch.setattr(runner, "schedule_strm_after_storage_drain", lambda *a, **k: None)
    monkeypatch.setattr(runner, "_worker_running", True)
    runner._worker_loop(runtime, None, None)
    assert not runtime.active


def test_subtask_completion_registers_linkage_in_the_same_transaction(storage_database, monkeypatch, tmp_path):
    from sqlalchemy import select
    from backend.app.models.media_linkage import MediaLinkageJob

    factory, user_id = storage_database
    main_id = seed_main(factory, user_id, 1)
    with factory() as db:
        db.get(StorageMainTask, uuid.UUID(main_id)).config_snapshot = {"media_workflow": {"flow": "strm"}}
        db.commit()
    linkage_config = {"base_url": "http://strm", "api_key": "test", "directory_id": 1, "scrape_root": str(tmp_path), "media_root": "/media", "metatube_url": "http://meta", "metadata_sources": ["metatube:FANZA"]}
    monkeypatch.setattr("backend.app.modules.scraping.config.ScrapingConfigService.get_raw_config", lambda self: linkage_config)

    @event.listens_for(factory, "before_commit")
    def require_atomic_linkage(db):
        if threading.current_thread().name.startswith("storage-subtask"):
            child = db.scalar(select(StorageSubTask).where(StorageSubTask.main_task_id == uuid.UUID(main_id)))
            if child and child.status == "completed":
                assert db.scalar(select(MediaLinkageJob).where(MediaLinkageJob.source_storage_task_id == uuid.UUID(main_id))) is not None, "completion must not commit without its durable linkage job"

    def execute(context):
        context.subtask.status = "completed"

    monkeypatch.setattr("backend.app.modules.storage.worker.steps.execute_subtask_pipeline", execute)
    monkeypatch.setattr("backend.app.modules.storage.worker.movie_sync.sync_movie_storage_after_subtask", lambda *a: None)
    provider_factory = type("Factory", (), {"create": lambda self, config: object()})()
    runner.process_main_task(Runtime(), provider_factory, None, main_id)
    with factory() as db:
        assert db.get(StorageMainTask, uuid.UUID(main_id)).status == "completed"
        assert db.query(MediaLinkageJob).count() == 1
