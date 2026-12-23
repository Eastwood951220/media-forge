from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.media_linkage import MediaLinkageJob
from backend.app.models.scraping_task import ScrapingTask

SECRET_FIELDS = {"api_key", "metatube_token", "jellyfin_api_key", "jellyfin_delete_webhook_secret"}


def now():
    return datetime.now(timezone.utc)


def create_job(db: Session, owner_id: uuid.UUID, config: dict, *, movie_ids: list,
               source_storage_task_id=None, source_key=None, delay=0) -> MediaLinkageJob:
    job = MediaLinkageJob(
        created_by=owner_id, status="queued", step="generate",
        movie_ids=list(dict.fromkeys(str(value) for value in movie_ids)),
        config_snapshot={key: value for key, value in config.items() if key not in SECRET_FIELDS},
        source_storage_task_id=source_storage_task_id, source_key=source_key,
        context={}, next_run_at=now() + timedelta(seconds=delay),
    )
    db.add(job)
    db.flush()
    return job


def register_storage_completion(db, main, config):
    from backend.app.modules.scraping.config import validate_run_config
    workflow = dict(main.config_snapshot or {}).get("media_workflow", {})
    if workflow.get("flow") == "storage":
        return None
    config = {**config, "auto_scrape_enabled": workflow.get("flow") != "strm"}
    if validate_run_config(config):
        return None
    successful = sorted(
        [sub for sub in main.subtasks if sub.status == "completed"], key=lambda sub: str(sub.id),
    )
    if not successful:
        return None
    db.flush()
    # Retried subtasks reuse IDs; their completion timestamps distinguish a new batch.
    def completion_time(value):
        if value is None:
            return ""
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    signature = ";".join(f"{sub.id}:{completion_time(sub.finished_at)}" for sub in successful)
    key = hashlib.sha256(f"{main.id}:{signature}".encode()).hexdigest()
    existing = db.scalar(select(MediaLinkageJob).where(MediaLinkageJob.source_key == key))
    if existing:
        return existing
    pending = db.scalar(select(MediaLinkageJob).where(
        MediaLinkageJob.source_storage_task_id == main.id,
        MediaLinkageJob.status == "queued", MediaLinkageJob.step == "generate",
    ).with_for_update())
    if pending:
        pending.source_key = key
        pending.movie_ids = list(dict.fromkeys(str(sub.movie_id) for sub in successful))
        pending.context = {}
        pending.next_run_at = now()
        db.flush()
        return pending
    return create_job(db, main.created_by, config, movie_ids=[sub.movie_id for sub in successful],
                      source_storage_task_id=main.id, source_key=key,
                      delay=0)


def owned_job(db, job_id, owner_id, *, lock=False):
    query = select(MediaLinkageJob).where(MediaLinkageJob.id == job_id,
                                         MediaLinkageJob.created_by == owner_id)
    if lock:
        query = query.with_for_update()
    job = db.scalar(query)
    if job is None:
        raise LookupError("联动任务不存在")
    return job


def reset_scraping_task(task):
    for item in task.items:
        if item.status != "success":
            item.status = "pending"
            item.step = "prepare"
            item.error_message = None
    task.status = "queued"
    task.cancel_requested = False
    task.finished_at = None
    task.error_message = None
    task.success_count = sum(item.status == "success" for item in task.items)
    task.failed_count = task.skipped_count = 0


def retry_job(db, job_id, owner_id):
    job = owned_job(db, job_id, owner_id, lock=True)
    if job.status != "failed":
        raise ValueError("只有失败的联动任务可以重试")
    if job.step in {"generate", "generate_sent"}:
        from backend.app.modules.scraping.config import ScrapingConfigService
        config = ScrapingConfigService().get_raw_config()
        workflow = {key: job.config_snapshot[key] for key in ("auto_scrape_enabled",) if key in job.config_snapshot}
        job.config_snapshot = {**{key: value for key, value in config.items() if key not in SECRET_FIELDS}, **workflow}
    if job.step == "generate_sent":
        job.step = "generate"  # Explicit user retry authorizes a possible re-send.
    if job.step == "scrape":
        for task in db.scalars(select(ScrapingTask).where(ScrapingTask.linkage_job_id == job.id)):
            if task.status in {"failed", "partial_failed", "cancelled", "running"}:
                reset_scraping_task(task)
    if job.step == "wait_files":
        context = dict(job.context)
        context.update(polls=0, quiet=0)
        job.context = context
    job.status, job.error_message, job.finished_at = "queued", None, None
    job.next_run_at = now()
    db.commit()
    return job


def recover_jobs(db):
    # Must run under the same process-wide/database lock as advance_job.
    for job in db.scalars(select(MediaLinkageJob).where(MediaLinkageJob.status == "running")):
        if job.step == "generate_sent":
            job.status = "failed"
            job.error_message = "STRM 请求结果不确定，请确认外部生成状态后重试"
            job.finished_at = now()
        else:
            job.status = "queued"
            job.next_run_at = now()
    # Linked tasks run only in the linkage worker, under its database lock.
    for task in db.scalars(select(ScrapingTask).where(
        ScrapingTask.linkage_job_id.is_not(None), ScrapingTask.status == "running",
    )):
        reset_scraping_task(task)
    db.commit()


def serialize_job(job):
    return {
        "id": str(job.id), "status": job.status, "step": job.step,
        "source": "storage" if job.source_key else "manual",
        "source_storage_task_id": str(job.source_storage_task_id) if job.source_storage_task_id else None,
        "movie_count": len(job.movie_ids), "scraping_task_ids": job.context.get("scraping_task_ids", []),
        "error_message": job.error_message,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "next_run_at": job.next_run_at.isoformat() if job.next_run_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def reset_idle_waits(db):
    """A new storage run invalidates any previously observed global idle interval."""
    for job in db.scalars(select(MediaLinkageJob).where(
        MediaLinkageJob.status == "queued", MediaLinkageJob.step == "generate",
    )):
        if job.context.get("idle_ready_at"):
            job.context = {}
            job.next_run_at = now()
