from __future__ import annotations

import hashlib
import json
import threading
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
from uuid import UUID

from sqlalchemy.orm import Session, load_only, raiseload

from backend.app.models.jellyfin_sync import JellyfinSyncState
from backend.app.modules.scraping.paths import normalize_code
from shared.database.models.content import Movie

_sync_lock = threading.Lock()
WATCH_SYNC_STATE_ID = 1
LIBRARY_SYNC_STATE_ID = 2


@dataclass
class JellyfinSyncResult:
    total_count: int
    matched_count: int
    ambiguous_count: int
    synced_at: str
    delete_bound_count: int = 0

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def config_fingerprint(config: Mapping[str, Any]) -> str:
    values = [str(config.get(key) or "") for key in (
        "jellyfin_base_url", "jellyfin_api_key", "media_root", "scrape_root",
    )]
    if config.get("jellyfin_delete_webhook_enabled"):
        values.append("delete-webhook-enabled")
    if config.get("jellyfin_delete_media_root"):
        values.append(str(config["jellyfin_delete_media_root"]))
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def _snapshot_valid(state: JellyfinSyncState | None) -> bool:
    from backend.app.modules.scraping.config import ScrapingConfigService
    return state is None or state.config_fingerprint is None or state.config_fingerprint == config_fingerprint(ScrapingConfigService().get_raw_config())


def watch_snapshot_valid(db: Session) -> bool:
    return _snapshot_valid(db.get(JellyfinSyncState, WATCH_SYNC_STATE_ID))


def library_snapshot_valid(db: Session) -> bool:
    state = db.get(JellyfinSyncState, LIBRARY_SYNC_STATE_ID)
    # Existing databases stored library ownership as part of the watch snapshot.
    if state is None or state.last_success_at is None:
        return watch_snapshot_valid(db)
    return _snapshot_valid(state)


def get_sync_state(db: Session, state_id: int = WATCH_SYNC_STATE_ID) -> JellyfinSyncState:
    state = db.get(JellyfinSyncState, state_id)
    if state is None:
        state = JellyfinSyncState(id=state_id)
        db.add(state)
        db.flush()
    return state


def _deletion_path(raw: str, config: Mapping[str, Any] | None) -> PurePosixPath | None:
    path = PurePosixPath(raw)
    if (path.anchor != "/" or ".." in path.parts or path.suffix.lower() != ".strm"
            or "\\" in raw or "\x00" in raw):
        return None
    if config is None or not config.get("jellyfin_delete_webhook_enabled"):
        return None
    cloud_root = PurePosixPath(str(config.get("media_root") or ""))
    jellyfin_root = PurePosixPath(str(config.get("jellyfin_delete_media_root") or cloud_root))
    if any(root.anchor != "/" or root == PurePosixPath("/") or ".." in root.parts for root in (cloud_root, jellyfin_root)):
        return None
    if jellyfin_root not in path.parents:
        return None
    return cloud_root / path.relative_to(jellyfin_root)


def _deletion_path_readable(path: PurePosixPath, config: Mapping[str, Any]) -> bool:
    relative = path.relative_to(PurePosixPath(str(config["media_root"])))
    # Only arm a deletion when the exact local STRM was observed readable
    # during this sync. A stale Jellyfin library alone cannot authorize deletion.
    local_root = Path(str(config.get("scrape_root") or ""))
    if not local_root.is_absolute() or local_root == local_root.parent or local_root.is_symlink() or not local_root.is_dir():
        return False
    local = local_root
    try:
        for part in relative.parts:
            local /= part
            if local.is_symlink():
                return False
        if local_root.resolve() not in local.resolve().parents or not local.is_file():
            return False
        with local.open("rb") as handle:
            if not handle.read(1):
                return False
    except (OSError, RuntimeError):
        return False
    return True


def _folder_key(path: str) -> str | None:
    if not path or not path.startswith("/"):
        return None
    normalized = PurePosixPath(path)
    return str(normalized.parent if normalized.suffix else normalized)


def _folder_suffix(path: str) -> tuple[str, ...]:
    return PurePosixPath(path).parts[-2:]


def library_for_item(item: dict, libraries: list[dict]) -> dict | None:
    path = PurePosixPath(str(item.get("Path") or ""))
    matches = []
    for library in libraries:
        if not library.get("ItemId"):
            continue
        for location in library.get("Locations") or []:
            if isinstance(location, str) and location.startswith("/"):
                root = PurePosixPath(location)
                if root == path or root in path.parents:
                    matches.append((len(root.parts), library))
    if not matches:
        return None
    deepest = max(depth for depth, _ in matches)
    candidates = {library["ItemId"]: library for depth, library in matches if depth == deepest}
    return next(iter(candidates.values())) if len(candidates) == 1 else None


def _last_played_at(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def sync_jellyfin_watch_state(
    db: Session,
    client: Any,
    *,
    page_size: int = 200,
    fingerprint: str | None = None,
    delete_config: Mapping[str, Any] | None = None,
) -> JellyfinSyncResult:
    if not _sync_lock.acquire(blocking=False):
        raise RuntimeError("Jellyfin 观看状态同步正在进行")
    try:
        return _sync_locked(db, client, page_size=page_size, fingerprint=fingerprint, update_watch=True, delete_config=delete_config)
    finally:
        _sync_lock.release()


def sync_jellyfin_library_membership(
    db: Session, client: Any, *, page_size: int = 200, fingerprint: str | None = None,
    delete_config: Mapping[str, Any] | None = None,
) -> JellyfinSyncResult:
    if not _sync_lock.acquire(blocking=False):
        raise RuntimeError("Jellyfin 同步正在进行")
    try:
        return _sync_locked(db, client, page_size=page_size, fingerprint=fingerprint, update_watch=False, delete_config=delete_config)
    finally:
        _sync_lock.release()


def _sync_locked(db: Session, client: Any, *, page_size: int, fingerprint: str | None, update_watch: bool, delete_config: Mapping[str, Any] | None) -> JellyfinSyncResult:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    state_id = WATCH_SYNC_STATE_ID if update_watch else LIBRARY_SYNC_STATE_ID
    state = get_sync_state(db, state_id)
    state.status = "running"
    state.last_attempt_at = now
    state.last_error = None
    db.commit()
    try:
        user_id = client.get_root_user_id()
        libraries = client.get_virtual_folders()
        items: list[dict] = []
        start = 0
        while True:
            page = client.get_items(user_id, start, page_size)
            rows = page["Items"]
            items.extend(rows)
            start += len(rows)
            total = int(page.get("TotalRecordCount", start))
            if not rows or start >= total:
                break
        by_folder: dict[str, list[dict]] = {}
        by_suffix: dict[tuple[str, ...], list[dict]] = {}
        by_code: dict[str, list[dict]] = {}
        delete_by_folder: dict[str, list[tuple[dict, PurePosixPath]]] = {}
        for item in items:
            mapped = _deletion_path(str(item.get("Path") or ""), delete_config)
            if mapped and library_for_item(item, libraries):
                delete_by_folder.setdefault(str(mapped.parent), []).append((item, mapped))
            key = _folder_key(str(item.get("Path") or ""))
            if key:
                by_folder.setdefault(key, []).append(item)
                by_suffix.setdefault(_folder_suffix(key), []).append(item)
                code = normalize_code(PurePosixPath(key).name)
                if code:
                    by_code.setdefault(code, []).append(item)
        fields = [Movie.id, Movie.code, Movie.scraping_folder, Movie.jellyfin_library_id, Movie.jellyfin_library_name,
                  Movie.jellyfin_delete_item_id, Movie.jellyfin_delete_path]
        if update_watch:
            fields.extend([
                Movie.jellyfin_item_id, Movie.jellyfin_watch_status, Movie.jellyfin_playback_position_ticks,
                Movie.jellyfin_last_played_at, Movie.jellyfin_play_count,
            ])
        movies = db.query(Movie).options(load_only(*fields), raiseload(Movie.magnets)).all()
        local_folder_counts: dict[str, int] = {}
        local_suffix_counts: Counter[tuple[str, ...]] = Counter()
        local_code_counts = Counter(normalize_code(movie.code or "") for movie in movies)
        for movie in movies:
            key = str(PurePosixPath(movie.scraping_folder or ""))
            if movie.scraping_folder:
                local_folder_counts[key] = local_folder_counts.get(key, 0) + 1
                local_suffix_counts[_folder_suffix(key)] += 1
        matched = ambiguous = delete_bound_count = 0
        for movie in movies:
            key = str(PurePosixPath(movie.scraping_folder or ""))
            candidates = by_folder.get(key, []) if movie.scraping_folder else []
            duplicate_local = local_folder_counts.get(key, 0) > 1
            if not candidates and not duplicate_local and movie.scraping_folder:
                suffix = _folder_suffix(key)
                candidates = by_suffix.get(suffix, [])
                duplicate_local = local_suffix_counts[suffix] > 1
            if not candidates and not duplicate_local:
                code = normalize_code(movie.code or "")
                if code:
                    candidates = by_code.get(code, [])
                    duplicate_local = local_code_counts[code] > 1
            # Deletion requires an exact STRM path, never suffix/code fallback.
            # Clear stale bindings each successful sync; a delayed event then fails closed.
            movie.jellyfin_delete_item_id = None
            movie.jellyfin_delete_path = None
            exact = delete_by_folder.get(key, [])
            if (len(exact) == 1 and local_folder_counts.get(key) == 1 and delete_config is not None
                    and _deletion_path_readable(exact[0][1], delete_config)):
                item, mapped_path = exact[0]
                try:
                    movie.jellyfin_delete_item_id = UUID(str(item["Id"])).hex
                    movie.jellyfin_delete_path = str(mapped_path)
                    delete_bound_count += 1
                except (KeyError, ValueError):
                    pass
            if len(candidates) != 1 or duplicate_local:
                movie.jellyfin_library_id = None
                movie.jellyfin_library_name = None
                if update_watch:
                    movie.jellyfin_item_id = None
                    movie.jellyfin_playback_position_ticks = None
                    movie.jellyfin_last_played_at = None
                    movie.jellyfin_play_count = None
                    movie.jellyfin_watch_status = None if candidates or duplicate_local else "not_in_library"
                ambiguous += bool(candidates) or duplicate_local
                continue
            item = candidates[0]
            library = library_for_item(item, libraries)
            movie.jellyfin_library_id = str(library["ItemId"]) if library else None
            movie.jellyfin_library_name = str(library.get("Name") or library["ItemId"]) if library else None
            if update_watch:
                user_data = item.get("UserData") or {}
                position = int(user_data.get("PlaybackPositionTicks") or 0)
                movie.jellyfin_item_id = str(item["Id"])
                movie.jellyfin_playback_position_ticks = position
                movie.jellyfin_last_played_at = _last_played_at(user_data.get("LastPlayedDate"))
                movie.jellyfin_play_count = int(user_data.get("PlayCount") or 0)
                movie.jellyfin_watch_status = (
                    "played" if user_data.get("Played") else
                    "in_progress" if position > 0 else "unplayed"
                )
            matched += int(update_watch or library is not None)
        state_ids = (WATCH_SYNC_STATE_ID, LIBRARY_SYNC_STATE_ID) if update_watch else (LIBRARY_SYNC_STATE_ID,)
        for completed_id in state_ids:
            state = get_sync_state(db, completed_id)
            state.status = "success"
            state.last_attempt_at = now
            state.last_success_at = now
            state.last_error = None
            state.config_fingerprint = fingerprint
        db.commit()
        return JellyfinSyncResult(len(items), matched, ambiguous, now.isoformat(), delete_bound_count)
    except Exception as exc:
        db.rollback()
        state = get_sync_state(db, state_id)
        state.status = "failed"
        key = str(getattr(client, "api_key", "") or "")
        state.last_error = str(exc).replace(key, "***")[:1000] if key else str(exc)[:1000]
        db.commit()
        raise
