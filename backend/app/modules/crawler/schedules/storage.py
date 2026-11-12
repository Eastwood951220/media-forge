from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
from backend.app.models.crawler_schedule import CrawlerScheduleRun, CrawlerScheduleRunCrawlRun
from backend.app.modules.storage.runtime.redis_state import StorageRuntimeState
from backend.app.modules.storage.tasks.service import StorageTaskService
from backend.app.core.dependencies import get_redis
from backend.app.modules.storage.config.service import StorageConfigService

TERMINAL_RUN_STATUSES = {"completed", "failed", "stopped"}


def process_schedule_run_completion(db: Session, run: CrawlRun) -> None:
    if run.schedule_run_id is None:
        return
    schedule_run = db.get(CrawlerScheduleRun, run.schedule_run_id)
    if schedule_run is None or schedule_run.storage_status in {"created", "skipped", "failed"}:
        return
    _finalize_schedule_run(db, schedule_run)


def _finalize_schedule_run(db: Session, schedule_run: CrawlerScheduleRun) -> None:
    schedule_run = db.scalar(select(CrawlerScheduleRun).where(CrawlerScheduleRun.id == schedule_run.id).with_for_update().execution_options(populate_existing=True))
    if schedule_run.storage_status in {"created", "skipped", "failed"}:
        return
    if not (schedule_run.workflow_snapshot or {}).get("dispatch_complete", True):
        return
    schedule = schedule_run.schedule
    if schedule is None:
        return
    linked_runs = (
        db.query(CrawlRun)
        .join(CrawlerScheduleRunCrawlRun, CrawlerScheduleRunCrawlRun.crawl_run_id == CrawlRun.id)
        .filter(CrawlerScheduleRunCrawlRun.schedule_run_id == schedule_run.id)
        .populate_existing()
        .all()
    )
    if any(linked.status not in TERMINAL_RUN_STATUSES for linked in linked_runs):
        return
    schedule_run.finished_at = datetime.now()
    if all(linked.status == "completed" for linked in linked_runs):
        schedule_run.status = "completed"
    elif any(linked.status == "completed" for linked in linked_runs):
        schedule_run.status = "partial_failed"
    else:
        schedule_run.status = "failed"
    from backend.app.modules.crawler.schedules.postprocessing import workflow_snapshot
    snapshot = schedule_run.workflow_snapshot or workflow_snapshot(schedule)
    schedule_run.workflow_snapshot = snapshot
    if not snapshot["enabled"]:
        schedule_run.storage_status = "disabled"
        db.commit()
        return
    # Persist the finalized status before touching storage so a storage
    # failure cannot strand the schedule run in "running".
    db.commit()
    process_schedule_storage(db, schedule_run)


def process_schedule_storage(db, schedule_run):
    from backend.app.modules.crawler.schedules.schemas import PostprocessConfig
    from backend.app.modules.crawler.schedules.postprocessing import filter_movies
    from shared.database.models.content import Movie
    schedule_run = db.scalar(select(CrawlerScheduleRun).where(
        CrawlerScheduleRun.id == schedule_run.id).with_for_update().execution_options(populate_existing=True))
    if schedule_run.storage_status != "pending":
        return
    snapshot = schedule_run.workflow_snapshot
    if not snapshot:
        return
    ids = select(CrawlRunDetailTask.movie_id).join(
        CrawlerScheduleRunCrawlRun, CrawlerScheduleRunCrawlRun.crawl_run_id == CrawlRunDetailTask.run_id,
    ).where(CrawlerScheduleRunCrawlRun.schedule_run_id == schedule_run.id,
            CrawlRunDetailTask.status == "saved", CrawlRunDetailTask.movie_id.is_not(None)).distinct()
    candidates = list(db.scalars(select(Movie).where(Movie.id.in_(ids)).options(selectinload(Movie.magnets))))
    rules = PostprocessConfig(**snapshot.get("rules", {}))
    matches = filter_movies(candidates, rules)
    summary = {"candidate_count": len(candidates), "matched_count": len(matches),
               "excluded_count": len(candidates) - len(matches), "rules": rules.model_dump()}
    if not matches:
        schedule_run.storage_status = "skipped"
        schedule_run.result = {**(schedule_run.result or {}), "postprocessing": summary,
                               "storage_message": "本次没有符合筛选规则的影片"}
        db.commit()
        return
    try:
        service = StorageTaskService(db, StorageConfigService(), runtime=None)
        task = service.create_schedule_push(
            movie_ids=[movie.id for movie in matches], user_id=schedule_run.owner_id,
            storage_mode=snapshot.get("storage_mode", "single"),
            selected_storage_location=snapshot.get("selected_storage_location"),
            config_overrides={"media_workflow": {"flow": rules.flow, "schedule_run_id": str(schedule_run.id)}},
            commit=False,
        )
        if not any(sub.status == "queued" for sub in task.subtasks):
            task.status, task.finished_at = "completed", datetime.now()
        schedule_run.storage_task_id, schedule_run.storage_status = task.id, "created"
        schedule_run.result = {**(schedule_run.result or {}), "postprocessing": summary}
        db.commit()
    except Exception as exc:
        db.rollback()
        schedule_run.storage_status, schedule_run.storage_error = "failed", str(exc)[:1000]
        db.commit()


def dispatch_pending_schedule_storage(db):
    """Durable bridge: creating storage and its schedule association commits before Redis dispatch."""
    from backend.app.models.storage_task import StorageMainTask
    from backend.app.modules.storage.worker.runner import ensure_storage_worker_started
    rows = list(db.scalars(select(CrawlerScheduleRun).where(
        CrawlerScheduleRun.storage_status == "pending",
        CrawlerScheduleRun.status.in_(["completed", "partial_failed", "failed"]),
    ).limit(10)))
    for row in rows:
        process_schedule_storage(db, row)
    queued = list(db.scalars(select(StorageMainTask).where(
        StorageMainTask.source == "crawler_schedule", StorageMainTask.status == "queued",
    ).order_by(StorageMainTask.queued_at, StorageMainTask.id).limit(10)))
    for task in queued:
        row = db.scalar(select(CrawlerScheduleRun).where(CrawlerScheduleRun.storage_task_id == task.id))
        try:
            config_service = StorageConfigService()
            runtime = StorageRuntimeState(get_redis())
            runtime.ensure_main_task_queued(str(task.id))
            ensure_storage_worker_started(runtime, config_service.provider_factory, config_service)
            if row:
                row.storage_error = None
        except Exception as exc:
            if row:
                row.storage_error = f"等待存储队列恢复: {type(exc).__name__}"
        db.commit()


def finalize_stalled_schedule_runs(db: Session) -> int:
    """Finalize schedule runs stranded in ``running`` by a backend restart.

    ``cleanup_interrupted_runs`` marks interrupted crawler runs "stopped"
    directly (bypassing ``finalize_run``), so a schedule run whose linked
    crawler runs were stopped that way would otherwise keep ``status="running"``
    and ``storage_status="pending"`` forever, hiding a running trigger from
    history and silently skipping auto-storage. Called on startup after the
    crawler-run cleanup once every linked run is terminal.
    """
    stalled = db.query(CrawlerScheduleRun).filter(CrawlerScheduleRun.status == "running").all()
    finalized = 0
    for schedule_run in stalled:
        linked_runs = (
            db.query(CrawlRun)
            .join(CrawlerScheduleRunCrawlRun, CrawlerScheduleRunCrawlRun.crawl_run_id == CrawlRun.id)
            .filter(CrawlerScheduleRunCrawlRun.schedule_run_id == schedule_run.id)
            .all()
        )
        if not linked_runs:
            # Running rows without links are not persisted in practice — skip.
            continue
        if any(linked.status not in TERMINAL_RUN_STATUSES for linked in linked_runs):
            continue
        if schedule_run.workflow_snapshot and not schedule_run.workflow_snapshot.get("dispatch_complete", True):
            schedule_run.workflow_snapshot = {**schedule_run.workflow_snapshot, "dispatch_complete": True}
        _finalize_schedule_run(db, schedule_run)
        finalized += 1
    db.commit()
    return finalized
