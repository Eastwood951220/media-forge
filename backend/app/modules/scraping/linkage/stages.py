from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import uuid

from sqlalchemy import select

from backend.app.models.storage_task import StorageMainTask
from backend.app.modules.jellyfin.refresh import snapshot_strm_files, refresh_libraries_for_paths
from backend.app.modules.scraping.config import ScrapingConfigService, validate_run_config
from backend.app.modules.scraping.paths import (
    cloud_to_local,
    code_from_folder_name,
    local_to_cloud,
    normalize_code,
)
from backend.app.modules.scraping.scan import _scan_lock, iter_movie_folders, movie_target_folders
from backend.app.modules.scraping.strm import run_strm_generation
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
    if snapshot.get("jellyfin_auto_refresh_enabled"):
        endpoints.append("jellyfin_base_url")
    for key in endpoints:
        if snapshot.get(key) and current.get(key) != snapshot.get(key):
            label = {"base_url": "STRM", "jellyfin_base_url": "Jellyfin"}[key]
            raise ValueError(f"{label} 服务地址已变更，请恢复原地址或创建新的联动任务")
    return {**snapshot,
            **{key: snapshot.get(key) or current.get(key, "") for key in ("jellyfin_base_url",)},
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
                raise ValueError("请先配置有效的STRM 目录")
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
                raise ValueError("STRM 目录不可访问，等待挂载恢复后重试")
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
            job.step = "refresh"
        elif job.step in {"refresh", "create_scrape", "scrape"}:
            # Old checkpoints already completed the directory scan.
            job.step = "refresh"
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


def _scan_index_folder(movie: Movie, scrape_root: str, media_root: str) -> tuple[Path | None, str]:
    """Fall back to the scan index (walk the scrape root) when locations do not map."""
    if not scrape_root or not Path(scrape_root).is_dir():
        return None, ""
    wanted = normalize_code(movie.code or "")
    if not wanted:
        return None, ""
    candidates: list[Path] = []
    for folder, *_rest in iter_movie_folders(Path(scrape_root)):
        code = code_from_folder_name(folder.name)
        if code and normalize_code(code) == wanted:
            candidates.append(folder)
    if not candidates:
        return None, ""
    chosen = sorted(candidates, key=str)[0]
    cloud = local_to_cloud(scrape_root, media_root, chosen)
    if cloud is None:
        return None, ""
    return chosen, cloud


def _resolve_folder(movie: Movie, config: dict) -> tuple[Path | None, str]:
    scrape_root = str(config.get("scrape_root") or "")
    media_root = str(config.get("media_root") or "/media")
    for target in movie_target_folders(movie):
        local = cloud_to_local(scrape_root, media_root, target)
        if local is not None and local.is_dir():
            return local, target
    return _scan_index_folder(movie, scrape_root, media_root)
