from __future__ import annotations

from datetime import datetime, timezone
import logging
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import noload, selectinload

from backend.app.models.storage_task import StorageMainTask, StorageSubTask
from backend.app.modules.storage.worker.concurrency import storage_resource_locks
from backend.app.modules.storage.worker.context import StorageWorkerContext
from backend.app.modules.storage.worker.provider_session import close_storage_provider, mark_provider_creation_failed, open_storage_provider

logger = logging.getLogger(__name__)


def process_storage_subtask(runtime, provider_factory, task_id: str, subtask_id: str, linkage_config: dict) -> bool:
    from shared.database.session import get_session_factory

    factory = get_session_factory()
    # Read identifiers only, releasing the connection before waiting for a lock.
    with factory() as db:
        identity = db.execute(select(StorageSubTask.movie_id, StorageSubTask.movie_code).where(
            StorageSubTask.id == uuid.UUID(subtask_id), StorageSubTask.main_task_id == uuid.UUID(task_id),
        )).first()
    if identity is None:
        return False
    code = re.sub(r"[^A-Z0-9]", "", identity.movie_code.upper())
    with storage_resource_locks([f"movie:{identity.movie_id}", f"code:{code}"]):
        return _process_subtask(factory, runtime, provider_factory, task_id, subtask_id, linkage_config)


def _process_subtask(factory, runtime, provider_factory, task_id, subtask_id, linkage_config):
    from backend.app.modules.storage.worker.movie_sync import sync_movie_storage_after_subtask
    from backend.app.modules.storage.worker.steps import execute_subtask_pipeline

    with factory() as db:
        main = db.get(StorageMainTask, uuid.UUID(task_id), options=[noload(StorageMainTask.subtasks)])
        subtask = db.get(StorageSubTask, uuid.UUID(subtask_id), with_for_update=True)
        if main is None or subtask is None or subtask.status != "queued":
            return False
        if runtime.should_stop(task_id) or main.status != "running":
            return False
        config = dict(main.config_snapshot or {})
        config.setdefault("video_extensions", [".mp4", ".mkv", ".avi", ".wmv", ".flv", ".mov"])
        config.setdefault("minimum_video_size_mb", 100)
        subtask.status = "running"
        subtask.started_at = subtask.started_at or datetime.now(timezone.utc)
        context = StorageWorkerContext(db=db, main_task=main, subtask=subtask, config=config, provider=None, owner_id=str(main.created_by))
        context.publish_subtask()
        context.log("INFO", "存储 worker 开始执行子任务", {"main_task_id": task_id, "movie_id": str(subtask.movie_id)})
        client = None
        try:
            try:
                client, context.provider = open_storage_provider(provider_factory, config)
            except Exception as exc:
                mark_provider_creation_failed(subtask, task_id, exc)
                db.commit()
                context.publish_subtask()
                return False
            try:
                execute_subtask_pipeline(context)
                sync_movie_storage_after_subtask(db, context)
                if subtask.status == "completed":
                    _register_completion(db, main.id, linkage_config)
                db.commit()
                context.publish_subtask()
                context.log("INFO", "存储子任务执行结束", {"main_task_id": task_id, "status": subtask.status}, event="subtask_finished")
            except Exception as exc:
                db.rollback()
                subtask.status = "failed"
                subtask.error_message = str(exc)
                subtask.finished_at = datetime.now(timezone.utc)
                db.commit()
                context.publish_subtask()
                context.log("ERROR", f"存储子任务执行失败: {exc}", {"main_task_id": task_id}, event="subtask_failed")
                logger.exception("Storage subtask %s failed", subtask_id)
                try:
                    sync_movie_storage_after_subtask(db, context)
                    db.commit()
                except Exception:
                    db.rollback()
                    logger.exception("Failed to sync movie storage after subtask %s", subtask_id)
            return subtask.status in {"completed", "skipped"}
        finally:
            if client is not None:
                try:
                    close_storage_provider(client)
                except Exception:
                    logger.exception("Failed to close storage client for %s", subtask_id)


def _register_completion(db, main_id, linkage_config):
    from backend.app.modules.scraping.linkage.service import register_storage_completion

    db.flush()
    # Serialize linkage aggregation only at completion, never during download.
    # Explicit selectinload overrides the child's lightweight noload parent.
    main = db.scalar(select(StorageMainTask).where(StorageMainTask.id == main_id)
                     .options(selectinload(StorageMainTask.subtasks))
                     .with_for_update().execution_options(populate_existing=True))
    register_storage_completion(db, main, linkage_config)
