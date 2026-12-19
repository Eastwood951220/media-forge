from __future__ import annotations

from datetime import datetime, timezone

from backend.app.modules.storage.tasks.policies import order_magnet_candidates


def magnet_dicts_from_movie(movie) -> list[dict]:
    return [
        {
            "id": str(m.id),
            "magnet_url": m.magnet_url,
            "tags": list(m.tags or []),
            "name": m.name,
            "has_chinese_sub": m.has_chinese_sub,
            "weight": m.weight,
            "date": getattr(m, "date", "") or "",
            "size_mb": float(getattr(m, "size_mb", 0) or 0),
            "selected": m.selected,
        }
        for m in (movie.magnets or [])
        if (m.magnet_url or "").strip()
    ]


def ordered_magnet_attempts(movie, max_attempts: int) -> list[dict]:
    magnets = magnet_dicts_from_movie(movie)
    ranked = order_magnet_candidates(magnets, len(magnets))
    locations = [location for location in ((getattr(movie, "storage_summary", None) or {}).get("locations") or []) if isinstance(location, dict)]
    # A persisted selected flag can be stale. Unverified older media must not
    # stand in for a different candidate when multiple magnet identities exist.
    for index, magnet in enumerate(ranked):
        magnet["selected"] = index == 0
        magnet["require_magnet_identity"] = len(ranked) > 1 or any(
            location.get("magnet_id") and str(location["magnet_id"]) != magnet["id"] for location in locations
        )
        magnet["verified_locations"] = {
            str(location["path"]): int(location.get("size") or 0)
            for location in locations
            if location.get("path") and str(location.get("magnet_id") or "") == magnet["id"]
        }
    return ranked[:max_attempts]


def append_magnet_attempt(subtask, magnet: dict, success: bool) -> None:
    attempt_record = {
        "magnet_id": magnet.get("id"),
        "success": success,
        "status": subtask.status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    attempts = list(subtask.magnet_attempts or [])
    attempts.append(attempt_record)
    subtask.magnet_attempts = attempts


def mark_magnet_attempt_success(subtask, magnet: dict) -> None:
    attempts = list(subtask.magnet_attempts or [])
    magnet_id = magnet.get("id")
    for attempt in reversed(attempts):
        if attempt.get("magnet_id") == magnet_id:
            attempt["success"] = True
            attempt["status"] = subtask.status
            attempt["timestamp"] = datetime.now(timezone.utc).isoformat()
            subtask.magnet_attempts = attempts
            return
    append_magnet_attempt(subtask, magnet, True)
