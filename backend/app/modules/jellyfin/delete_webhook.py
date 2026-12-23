"""Fail-closed Jellyfin deletion linkage. Never trust an event-supplied file path."""
from __future__ import annotations

import logging
import os
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy.orm import Session, load_only, noload

from backend.app.models.jellyfin_sync import JellyfinSyncState
from backend.app.models.storage_task import StorageSubTask
from backend.app.modules.content.movies.delete_service import collect_cloud_delete_folders
from backend.app.modules.content.movies.storage_locations import KNOWN_STORAGE_SUFFIXES
from backend.app.modules.content.movies.storage_status import normalized_movie_storage_status, set_movie_storage_status
from backend.app.modules.jellyfin.sync import LIBRARY_SYNC_STATE_ID, _sync_lock, config_fingerprint
from backend.app.modules.storage.config.service import StorageConfigService
from shared.database.models.content import Movie

logger = logging.getLogger(__name__)
DELETE_GUARD_STATE_ID = 3
DELETE_COOLDOWN = timedelta(seconds=60)
MAX_EVENT_AGE = timedelta(minutes=10)


class UnsafeDelete(ValueError):
    """A deletion cannot be safely linked."""


class DeleteFailed(RuntimeError):
    """The cloud operation did not complete."""


def _uuid(value: object) -> str:
    try:
        return UUID(str(value)).hex
    except (ValueError, TypeError, AttributeError) as exc:
        raise UnsafeDelete("影片或服务 ID 无效") from exc


def _path(value: object) -> PurePosixPath:
    raw = str(value or "")
    path = PurePosixPath(raw)
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts or "\\" in raw or "\x00" in raw:
        raise UnsafeDelete("路径不安全")
    return path


def _strict_child(path: PurePosixPath, root: PurePosixPath) -> bool:
    return root != PurePosixPath("/") and root in path.parents


def _local_from_media(path: PurePosixPath, config: dict) -> Path:
    media_root = _path(config.get("media_root"))
    if not _strict_child(path, media_root):
        raise UnsafeDelete("路径不在媒体库根目录下")
    root = Path(str(config.get("scrape_root") or ""))
    if not root.is_absolute() or root == root.parent or root.is_symlink() or not root.is_dir():
        raise UnsafeDelete("NAS 刮削根目录不可用")
    relative = path.relative_to(media_root)
    target = root
    for part in relative.parts:
        target /= part
        if target.is_symlink():
            raise UnsafeDelete("NAS 路径包含符号链接")
    if root.resolve() not in target.resolve().parents:
        raise UnsafeDelete("NAS 路径越界")
    return target


def _missing_strm(local_file: Path, others: list[Movie], config: dict) -> None:
    # stat raises on permission/IO errors; do not interpret them as missing.
    folder = local_file.parent
    if not folder.parent.is_dir():
        raise UnsafeDelete("影片父目录不可用，可能是 NAS 挂载异常")
    try:
        local_file.stat()
    except FileNotFoundError:
        pass
    else:
        raise UnsafeDelete("STRM 仍存在")
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if (entry.is_symlink() or entry.is_dir(follow_symlinks=False)
                        or Path(entry.name).suffix.lower() not in {".nfo", ".jpg", ".jpeg", ".png", ".webp", ".srt", ".ass", ".vtt", ".txt"}):
                    raise UnsafeDelete("NAS 影片目录仍有其他文件或子目录")
    except FileNotFoundError:
        pass

    # A directory being absent is not proof of deletion, e.g. a missing mount.
    # Require at least one other known STRM in the same parent directory to be readable.
    for other in others:
        try:
            if other.jellyfin_delete_path:
                candidates = [_local_from_media(_path(other.jellyfin_delete_path), config)]
            elif other.scraping_folder:
                other_folder = _local_from_media(_path(other.scraping_folder), config)
                candidates = list(other_folder.glob("*.strm"))
            else:
                continue
            for candidate in candidates:
                if candidate.parent == folder or candidate.parent.parent != folder.parent or candidate.is_symlink():
                    continue
                if stat.S_ISREG(candidate.stat().st_mode):
                    with candidate.open("rb") as handle:
                        if handle.read(1):
                            return
        except (OSError, UnsafeDelete):
            continue
    raise UnsafeDelete("未能确认其他 NAS STRM 正常可读，暂停云端删除")


def _target(movie: Movie, others: list[Movie], storage_config: dict, folder: PurePosixPath) -> tuple[str, list[dict]]:
    root = _path(storage_config.get("target_folder"))
    if not _strict_child(folder, root):
        raise UnsafeDelete("云端目录不在目标根目录下")
    code = str(movie.code or "").upper()
    if not code or folder.name.upper() not in {code + suffix for suffix in KNOWN_STORAGE_SUFFIXES}:
        raise UnsafeDelete("云端目录和影片番号不一致")
    selected = []
    remaining = []
    for loc in (movie.storage_summary or {}).get("locations") or []:
        if not isinstance(loc, dict):
            raise UnsafeDelete("存储位置数据无效")
        path = _path(loc.get("path"))
        target = _path(loc.get("target_folder"))
        if target not in path.parents:
            raise UnsafeDelete("存储文件不在记录的目标目录下")
        if target == folder:
            selected.append(loc)
        elif target in folder.parents or folder in target.parents:
            raise UnsafeDelete("影片存储目录相互包含")
        else:
            remaining.append(loc)
    if not selected:
        raise UnsafeDelete("删除的 STRM 与已记录云端文件夹不完全匹配")
    for other in others:
        for raw in [other.scraping_folder, *collect_cloud_delete_folders(other)]:
            if not raw:
                continue
            other_folder = PurePosixPath(raw)
            if other_folder == folder or other_folder in folder.parents or folder in other_folder.parents:
                raise UnsafeDelete("目标文件夹与其他影片共用或相互包含")
    return str(folder), remaining


def _check_event(body: dict) -> tuple[str, str]:
    if body.get("NotificationType") != "ItemDeleted" or body.get("ItemType") != "Movie":
        raise UnsafeDelete("非 Movie ItemDeleted 事件")
    item_id = _uuid(body.get("ItemId"))
    server_id = _uuid(body.get("ServerId"))
    try:
        when = datetime.fromisoformat(str(body.get("UtcTimestamp") or "").replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError
        age = datetime.now(timezone.utc) - when
        if not -timedelta(minutes=1) <= age <= MAX_EVENT_AGE:
            raise ValueError
    except ValueError as exc:
        raise UnsafeDelete("事件时间无效或过期") from exc
    return item_id, server_id


def process_delete_webhook(db: Session, body: dict, config: dict, jellyfin) -> dict:
    item_id = None
    try:
        item_id, server_id = _check_event(body)
        if not _sync_lock.acquire(blocking=False):
            raise UnsafeDelete("Jellyfin 正在同步，暂不执行删除")
        try:
            result = _process_locked(db, item_id, server_id, config, jellyfin)
        finally:
            _sync_lock.release()
        logger.info("Jellyfin deletion item=%s result=%s", item_id, result)
        return result
    except UnsafeDelete as exc:
        db.rollback()
        logger.warning("Jellyfin deletion skipped item=%s: %s", item_id, exc)
        return {"status": "skipped", "reason": str(exc)}


def _process_locked(db: Session, item_id: str, server_id: str, config: dict, jellyfin) -> dict:
    state = db.get(JellyfinSyncState, LIBRARY_SYNC_STATE_ID)
    if not state or state.status != "success" or not state.last_success_at or state.config_fingerprint != config_fingerprint(config):
        raise UnsafeDelete("当前 Jellyfin 配置没有有效的影视库同步快照")
    movies = db.query(Movie).options(noload(Movie.magnets)).filter(Movie.jellyfin_delete_item_id == item_id).with_for_update().all()
    if len(movies) != 1:
        raise UnsafeDelete("无唯一的精确影片绑定，或已处理")
    movie = movies[0]
    if normalized_movie_storage_status(movie) != "stored":
        raise UnsafeDelete("影片不处于已存储状态")
    if db.query(StorageSubTask.id).filter(StorageSubTask.movie_id == movie.id,
            StorageSubTask.status.in_(["queued", "running", "pending", "waiting_download", "moving"])).first():
        raise UnsafeDelete("影片仍有存储任务在执行")
    item_path = _path(movie.jellyfin_delete_path)
    folder = _path(movie.scraping_folder)
    if item_path.suffix.lower() != ".strm" or item_path.parent != folder:
        raise UnsafeDelete("当前刮削目录已变化")
    others = db.query(Movie).options(load_only(Movie.id, Movie.scraping_folder, Movie.jellyfin_delete_path,
                                               Movie.storage_summary), noload(Movie.magnets)).filter(Movie.id != movie.id).all()
    local_file = _local_from_media(item_path, config)
    _missing_strm(local_file, others, config)
    if _uuid(jellyfin.get_server_id()) != server_id:
        raise UnsafeDelete("Webhook 并非配置的 Jellyfin 服务")
    if jellyfin.item_exists(item_id):
        raise UnsafeDelete("Jellyfin 中影片仍存在")

    # Guard state persists across restarts. Serialize destructive requests in the
    # database as well as in the existing in-process Jellyfin sync lock.
    guard = db.query(JellyfinSyncState).filter_by(id=DELETE_GUARD_STATE_ID).with_for_update().one_or_none()
    if guard is None:
        guard = JellyfinSyncState(id=DELETE_GUARD_STATE_ID, status="never")
        db.add(guard)
        db.flush()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if guard.last_attempt_at and now - guard.last_attempt_at < DELETE_COOLDOWN:
        raise UnsafeDelete("云端删除限流：60 秒内已有一次删除尝试")

    with StorageConfigService().open_provider() as (storage_config, provider):
        cloud_folder, remaining = _target(movie, others, storage_config, folder)
        remote_parent = provider.find_file(str(folder.parent))
        if not remote_parent or not remote_parent.is_directory or remote_parent.full_path != str(folder.parent):
            raise UnsafeDelete("云端父目录不可验证")
        remote = provider.find_file(cloud_folder)
        if remote is not None and (not remote.is_directory or remote.full_path != cloud_folder):
            raise UnsafeDelete("云端路径并非精确的文件夹")
        # Recheck just before write; do not remove a regenerated STRM.
        _missing_strm(_local_from_media(item_path, config), others, config)
        guard.last_attempt_at = now
        try:
            if remote is not None:
                result = provider.delete_file(cloud_folder)
                if not result.success:
                    raise DeleteFailed("CloudDrive2 拒绝删除")
        except Exception as exc:
            guard.status = "failed"
            guard.last_error = "CloudDrive2 删除失败"
            db.commit()
            logger.exception("Jellyfin cloud deletion failed item=%s folder=%s", item_id, cloud_folder)
            raise DeleteFailed("CloudDrive2 删除失败") from exc

        set_movie_storage_status(movie, "stored" if remaining else "not_stored",
                                 source="jellyfin_delete_webhook", locations=remaining)
        # Remove legacy target references for exactly the removed folder only.
        summary = dict(movie.storage_summary)
        for key in ("tasks", "target_folders"):
            if isinstance(summary.get(key), list):
                summary[key] = [p for p in summary[key] if not isinstance(p, str) or
                                (PurePosixPath(p) != folder and folder not in PurePosixPath(p).parents)]
        movie.storage_summary = summary
        movie.scraping_folder = None
        movie.scraping_status = "not_scraped"
        movie.scraping_checked_at = now
        movie.jellyfin_delete_item_id = movie.jellyfin_delete_path = None
        movie.jellyfin_item_id = movie.jellyfin_library_id = movie.jellyfin_library_name = None
        movie.jellyfin_watch_status = "not_in_library"
        movie.jellyfin_playback_position_ticks = movie.jellyfin_last_played_at = movie.jellyfin_play_count = None
        guard.status = "success"
        guard.last_success_at = now
        guard.last_error = None
        db.commit()
    return {"status": "deleted", "movie_id": str(movie.id), "cloud_folder": cloud_folder,
            "already_missing": remote is None}
