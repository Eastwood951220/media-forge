from __future__ import annotations

from sqlalchemy.orm import Session


def sync_movie_storage_after_subtask(db: Session, context) -> None:
    from backend.app.modules.content.movies.storage_locations import target_folder_specs_from_subtask
    from backend.app.modules.content.movies.storage_status import (
        STORAGE_STATUS_NOT_STORED,
        set_movie_storage_status,
        sync_movie_storage_status,
    )
    from backend.app.modules.storage.tasks.events import publish_movie_storage_updated
    from shared.database.models.content import Movie

    movie = db.get(Movie, context.subtask.movie_id)
    if movie is None:
        return
    if context.subtask.status == "completed":
        sync_movie_storage_status(
            db=db,
            movie=movie,
            provider=context.provider,
            config=context.config,
            source="storage_worker",
            target_folders=target_folder_specs_from_subtask(context.subtask),
            main_task_id=str(context.main_task.id),
            sub_task_id=str(context.subtask.id),
            storage_mode=context.subtask.storage_mode,
        )
        # Record provenance only for paths verified by the actual attempt.
        verified = {}
        for item in context.subtask.moved_files or []:
            if not item.get("magnet_id") or not item.get("size"):
                continue
            for path in [item.get("moved_path"), *(item.get("copied_paths") or [])]:
                if path:
                    verified[path] = (item["magnet_id"], int(item["size"]))
        summary = dict(movie.storage_summary or {})
        locations = [dict(location) for location in summary.get("locations", [])]
        for location in locations:
            identity = verified.get(location.get("path"))
            if identity and int(location.get("size") or 0) == identity[1]:
                location["magnet_id"] = identity[0]
        summary["locations"] = locations
        movie.storage_summary = summary
    elif context.subtask.status in {"failed", "skipped"}:
        set_movie_storage_status(
            movie,
            STORAGE_STATUS_NOT_STORED,
            source="storage_worker",
            main_task_id=str(context.main_task.id),
            sub_task_id=str(context.subtask.id),
            storage_mode=context.subtask.storage_mode,
        )
    db.flush()
    publish_movie_storage_updated(db, context.owner_id, movie.id)
