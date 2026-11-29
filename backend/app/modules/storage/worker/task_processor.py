from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, wait
from datetime import datetime, timezone
import logging
import uuid

from sqlalchemy.orm import Session

from backend.app.models.storage_task import StorageMainTask
from backend.app.modules.storage.worker.concurrency import MAX_SUBTASKS, subtask_executor

logger = logging.getLogger(__name__)


def publish_main_with_recomputed_counts(db: Session, repository, main_task: StorageMainTask, linkage_config: dict | None = None) -> None:
    from backend.app.modules.storage.tasks.events import publish_storage_main_updated

    repository.recompute_counts(main_task)
    if linkage_config is not None:
        from backend.app.modules.scraping.linkage.service import register_storage_completion
        register_storage_completion(db, main_task, linkage_config)
    db.commit()
    publish_storage_main_updated(main_task)


def _publish_progress(factory, task_id, linkage_config, *, final=False, runtime=None, error=None):
    from backend.app.modules.storage.tasks.repository import StorageTaskRepository

    # Each update reads committed child state; no identity map crosses threads.
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(task_id), with_for_update=True)
        if main is None:
            return
        if final:
            if main.status == "stopping" or runtime.should_stop(task_id):
                main.status = "stopped"
            elif error or any(sub.status in {"failed", "queued", "running"} for sub in main.subtasks):
                main.status = "failed"
            else:
                main.status = "completed"
            main.finished_at = datetime.now(timezone.utc)
            if error:
                main.error_message = str(error)
            # A terminal event may trigger an immediate retry. Remove the old
            # active registration before making that terminal state visible.
            # The single runner still owns this future until it returns.
            release = getattr(runtime, "release_main_task", None)
            if callable(release):
                release(task_id)
        publish_main_with_recomputed_counts(db, StorageTaskRepository(db), main, linkage_config)


def process_main_task(runtime, provider_factory, config_service, task_id: str) -> bool:
    from backend.app.modules.scraping.config import ScrapingConfigService
    from backend.app.modules.scraping.linkage.service import reset_idle_waits
    from backend.app.modules.storage.worker.subtask_processor import process_storage_subtask
    from shared.database.session import get_session_factory

    factory = get_session_factory()
    linkage_config = ScrapingConfigService().get_raw_config()
    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(task_id), with_for_update=True)
        if main is None or main.status not in {"queued", "stopping"}:
            return False
        stopped = main.status == "stopping" or runtime.should_stop(task_id)
        if not stopped:
            reset_idle_waits(db)
            main.status = "running"
            main.started_at = main.started_at or datetime.now(timezone.utc)
        subtask_ids = [str(sub.id) for sub in main.subtasks if sub.status == "queued"]
        db.commit()
    logger.info("Storage main task %s claimed by worker", task_id)
    pending = set()
    error = None
    remaining = iter([] if stopped else subtask_ids)
    exhausted = stopped
    try:
        while pending or not exhausted:
            while not exhausted and len(pending) < MAX_SUBTASKS:
                if runtime.should_stop(task_id):
                    exhausted = True
                    break
                subtask_id = next(remaining, None)
                if subtask_id is None:
                    exhausted = True
                    break
                pending.add(subtask_executor.submit(process_storage_subtask, runtime, provider_factory, task_id, subtask_id, linkage_config))
            if not pending:
                break
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                pending.remove(future)
                try:
                    future.result()
                except Exception as exc:
                    error = exc
                    logger.exception("Storage subtask worker crashed for main %s", task_id)
            _publish_progress(factory, task_id, linkage_config)
    except Exception as exc:
        error = exc
        logger.exception("Storage main coordinator failed for %s", task_id)
    finally:
        # Global executor is shared: wait only for this main's work before finalizing.
        for future in pending:
            try:
                future.result()
            except Exception as exc:
                error = exc
        _publish_progress(factory, task_id, linkage_config, final=True, runtime=runtime, error=error)
    return True
