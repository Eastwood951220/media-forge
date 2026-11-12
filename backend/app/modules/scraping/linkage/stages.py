from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import uuid

from sqlalchemy import select

from backend.app.models.scraping_task import ScrapingTask
from backend.app.models.storage_task import StorageMainTask
from backend.app.modules.jellyfin.refresh import snapshot_strm_files, refresh_libraries_for_paths
from backend.app.modules.scraping.config import ScrapingConfigService, validate_run_config
from backend.app.modules.scraping.scan import _scan_lock
from backend.app.modules.scraping.strm import run_strm_generation
from backend.app.modules.scraping.tasks.item_runner import _resolve_folder
from backend.app.modules.scraping.tasks.service import ScrapingTaskService, MAX_TASK_ITEMS
from backend.app.modules.scraping.linkage.service import now, SECRET_FIELDS
from shared.database.models.content import Movie

POLL_SECONDS = 5
MAX_POLLS = 120
QUIET_POLLS = 6


def current_config():
    return ScrapingConfigService().get_raw_config()


def storage_idle(db):
    from backend.app.modules.storage.worker.runner import is_storage_worker_idle
    from backend.app.modules.storage.runtime.redis_state import StorageRuntimeState
    from backend.app.core.dependencies import get_redis
    return (is_storage_worker_idle()
            and not db.scalar(select(StorageMainTask.id).where(
                StorageMainTask.status.in_(["queued", "running", "stopping"])).limit(1))
            and StorageRuntimeState(get_redis()).pending_main_task_count() == 0)


def _snapshot(root):
    return {str(path): list(signature) for path, signature in snapshot_strm_files(Path(root)).items()}


def _runtime_config(job):
    current = current_config()
    snapshot = job.config_snapshot
    endpoints = ["base_url"]
    if snapshot.get("auto_scrape_enabled", True):
        endpoints.append("metatube_url")
    if snapshot.get("jellyfin_auto_refresh_enabled"):
        endpoints.append("jellyfin_base_url")
    for key in endpoints:
        if snapshot.get(key) and current.get(key) != snapshot.get(key):
            label = {"base_url": "STRM", "metatube_url": "MetaTube", "jellyfin_base_url": "Jellyfin"}[key]
            raise ValueError(f"{label} 服务地址已变更，请恢复原地址或创建新的联动任务")
    return {**snapshot,
            **{key: snapshot.get(key) or current.get(key, "") for key in ("metatube_url", "jellyfin_base_url")},
            **{key: current.get(key, "") for key in SECRET_FIELDS}}


def _fail(db, job, exc, config):
    message = str(exc)
    for key in SECRET_FIELDS:
        secret = str(config.get(key) or "")
        if secret:
            message = message.replace(secret, "***")
    job.status, job.error_message, job.finished_at = "failed", message[:1000], now()
    db.commit()


def _target_files(db, job, config, current):
    if not job.movie_ids:
        return [], {}, False
    folders, paths = {}, []
    for movie_id in job.movie_ids:
        movie = db.get(Movie, uuid.UUID(movie_id))
        if movie is None:
            raise ValueError("联动影片已删除")
        local, cloud = _resolve_folder(movie, config)
        if local is None:
            return [], {}, False
        files = [name for name in current if Path(name).parent == local]
        if not files:
            return [], {}, False
        folders[movie_id] = cloud
        paths.extend(files)
    return sorted(set(paths)), folders, True


def advance_job(db, job):
    config = {}
    try:
        config = _runtime_config(job)
        job.status = "running"
        db.commit()
        context = dict(job.context or {})
        if job.step == "generate":
            if not storage_idle(db):
                job.context = {}
                job.next_run_at = now() + timedelta(seconds=POLL_SECONDS)
                job.status = "queued"
                db.commit()
                return
            if job.source_key:
                ready_at = context.get("idle_ready_at")
                if ready_at is None:
                    deadline = now() + timedelta(seconds=int(config.get("trigger_delay_seconds") or 30))
                    job.context = {"idle_ready_at": deadline.isoformat()}
                    job.next_run_at, job.status = deadline, "queued"
                    db.commit()
                    return
                if now() < datetime.fromisoformat(ready_at):
                    job.next_run_at = datetime.fromisoformat(ready_at)
                    job.status = "queued"
                    db.commit()
                    return
            reason = validate_run_config(config)
            if reason:
                raise ValueError(reason)
            if not Path(str(config.get("scrape_root") or "")).is_dir() or not config.get("scrape_root"):
                raise ValueError("请先配置有效的刮削目录")
            if job.movie_ids and config.get("auto_scrape_enabled", True) and not config.get("metatube_url"):
                raise ValueError("请先配置 MetaTube Server 地址")
            context = {"before": _snapshot(config["scrape_root"]), "previous": {},
                       "changed": [], "quiet": 0, "polls": 0}
            job.context, job.step = context, "generate_sent"
            db.commit()  # Durable uncertainty boundary BEFORE the non-idempotent request.
            result = run_strm_generation(config)
            if not result.success:
                raise RuntimeError(result.message)
            job.step = "wait_files"
        elif job.step == "generate_sent":
            raise RuntimeError("STRM 请求结果不确定，请确认外部生成状态后重试")
        elif job.step == "wait_files":
            root = Path(config["scrape_root"])
            if not root.is_dir():
                raise ValueError("刮削目录不可访问，等待挂载恢复后重试")
            current = _snapshot(str(root))
            changed = set(context.get("changed", []))
            changed.update(path for path, sig in current.items() if context.get("before", {}).get(path) != sig)
            context["changed"] = sorted(changed)
            context["polls"] = context.get("polls", 0) + 1
            context["quiet"] = context.get("quiet", 0) + 1 if current == context.get("previous") else 0
            context["previous"] = current
            paths, folders, ready = _target_files(db, job, config, current)
            if not job.movie_ids:
                paths, ready = sorted(current), bool(current)
            if ready and context["quiet"] >= QUIET_POLLS:
                context.update(changed=paths, folders=folders)
                job.step = "scan"
            elif context["polls"] >= MAX_POLLS:
                raise TimeoutError("等待目标 STRM 文件生成并稳定超时，请检查外部生成服务后重试")
        elif job.step == "scan":
            # ScanSummary() otherwise silently means either empty tree or lock contention.
            if not _scan_lock.acquire(blocking=False):
                job.status = "queued"
                job.next_run_at = now() + timedelta(seconds=POLL_SECONDS)
                db.commit()
                return
            try:
                from backend.app.modules.scraping.scan import _scan_directory
                _scan_directory(db, config)
            finally:
                _scan_lock.release()
            if job.source_key is None:
                from backend.app.modules.content.movies.storage_status import normalized_movie_storage_status
                candidates = []
                folders = {}
                for movie in db.scalars(select(Movie)):
                    if normalized_movie_storage_status(movie) != "stored" or movie.scraping_status == "scraped":
                        continue
                    local, cloud = _resolve_folder(movie, config)
                    if local is not None and any(Path(path).parent == local for path in context.get("changed", [])):
                        candidates.append(str(movie.id))
                        folders[str(movie.id)] = cloud
                job.movie_ids = candidates
                context["folders"] = folders
            job.step = "create_scrape"
        elif job.step == "create_scrape":
            tasks = []
            service = ScrapingTaskService(db)
            needed = [str(movie.id) for movie in db.scalars(select(Movie).where(
                Movie.id.in_([uuid.UUID(value) for value in job.movie_ids]),
            )) if movie.scraping_status != "scraped"]
            if not config.get("auto_scrape_enabled", True):
                needed = []
            for start in range(0, len(needed), MAX_TASK_ITEMS):
                ids = [uuid.UUID(value) for value in needed[start:start + MAX_TASK_ITEMS]]
                task = service.create_task(ids, job.created_by, config=config, commit=False)
                task.linkage_job_id = job.id
                task.config_snapshot = {**task.config_snapshot, "linkage_folders": context.get("folders", {})}
                tasks.append(str(task.id))
            context["scraping_task_ids"] = tasks
            job.step = "scrape"
            # Child tasks and phase transition share ONE transaction.
        elif job.step == "scrape":
            from backend.app.modules.scraping.tasks.worker import run_task
            tasks = list(db.scalars(select(ScrapingTask).where(ScrapingTask.linkage_job_id == job.id)
                                    .order_by(ScrapingTask.created_at, ScrapingTask.id)))
            pending = next((task for task in tasks if task.status == "queued"), None)
            if pending:
                db.commit()
                run_task(pending.id)
                db.expire_all()
                job.status = "queued"
                job.next_run_at = now()
                db.commit()
                return
            if any(task.status != "success" for task in tasks):
                raise RuntimeError("自动刮削未全部成功，请查看关联刮削任务；重试仅处理未成功条目")
            if len(tasks) != len(context.get("scraping_task_ids", [])):
                raise RuntimeError("关联刮削任务已删除")
            job.step = "refresh"
        elif job.step == "refresh":
            if config.get("jellyfin_auto_refresh_enabled"):
                results = refresh_libraries_for_paths(config, [Path(p) for p in context.get("changed", [])])
                context["refresh_results"] = [result.to_dict() for result in results]
                if not results:
                    raise RuntimeError("未找到匹配的 Jellyfin 影视库，请检查目录映射")
                failed = [result for result in results if not result.accepted]
                if failed:
                    raise RuntimeError("Jellyfin 刷新失败: " + "; ".join(
                        f"{result.name}: {result.error or '未受理'}" for result in failed
                    ))
            job.step = "done"
            job.status, job.finished_at = "success", now()
        else:
            raise ValueError(f"未知联动阶段: {job.step}")
        job.context = context
        if job.step != "done":
            job.status = "queued"
            job.next_run_at = now() + timedelta(seconds=POLL_SECONDS if job.step == "wait_files" else 0)
        db.commit()
    except Exception as exc:
        db.rollback()
        # Changes from the failed wait poll must survive retries and restart.
        if job.step == "wait_files" and 'context' in locals():
            job.context = context
        _fail(db, job, exc, config)
