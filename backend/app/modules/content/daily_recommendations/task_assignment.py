from __future__ import annotations

import re
import unicodedata
import uuid
from urllib.parse import parse_qs, urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.models.crawl_task import CrawlTask, CrawlTaskUrl

SYSTEM_TASK_NAME = "每日推荐"
SYSTEM_STORAGE_LOCATION = "每日推荐"

_ALIAS_SPLIT_RE = re.compile(r"[,，、]")


def normalize_match_text(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().casefold()
    return " ".join(text.split())


def _tokens(*values: object) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        raw = normalize_match_text(value)
        if raw:
            tokens.add(raw)
        for part in _ALIAS_SPLIT_RE.split(str(value or "")):
            normalized_part = normalize_match_text(part)
            if normalized_part:
                tokens.add(normalized_part)
    return tokens


def _url_tokens(url: CrawlTaskUrl) -> set[str]:
    values: list[object] = [url.url_name]
    if url.url_type == "search":
        values.extend(parse_qs(urlparse(url.url or "").query).get("q", []))
    return _tokens(*values)


def _movie_match_fields(movie_payload: dict) -> dict[str, set[str]]:
    code = normalize_match_text(movie_payload.get("code"))
    code_prefix = code.split("-", 1)[0] if "-" in code else code

    def value_set(values: object) -> set[str]:
        if isinstance(values, (list, tuple, set)):
            return {
                normalize_match_text(value)
                for value in values
                if normalize_match_text(value)
            }
        normalized = normalize_match_text(values)
        return {normalized} if normalized else set()

    return {
        "actors": value_set(movie_payload.get("actors") or []),
        "tags": value_set(movie_payload.get("tags") or []),
        "makers": value_set(movie_payload.get("maker")),
        "directors": value_set(movie_payload.get("director")),
        "series": value_set(movie_payload.get("series")),
        "codes": {value for value in (code, code_prefix) if value},
    }


def task_matches_movie(task: CrawlTask, movie_payload: dict) -> bool:
    if task.is_system:
        return False

    fields = _movie_match_fields(movie_payload)
    all_metadata = set().union(
        fields["actors"],
        fields["tags"],
        fields["makers"],
        fields["directors"],
        fields["series"],
        fields["codes"],
    )
    if _tokens(task.name) & all_metadata:
        return True

    for url in task.urls or []:
        tokens = _url_tokens(url)
        if not tokens:
            continue
        url_type = str(url.url_type or "").strip().lower()
        if url_type in {"actors", "actor"} and tokens & fields["actors"]:
            return True
        if url_type in {"makers", "maker"} and tokens & fields["makers"]:
            return True
        if url_type in {"directors", "director"} and tokens & fields["directors"]:
            return True
        if url_type == "series" and tokens & fields["series"]:
            return True
        if url_type in {"tags", "tag"} and tokens & fields["tags"]:
            return True
        if url_type == "video_codes" and tokens & fields["codes"]:
            return True
        if url_type in {"lists", "search", "detail", ""} and tokens & all_metadata:
            return True
    return False


def match_tasks_for_movie(tasks: list[CrawlTask], movie_payload: dict) -> list[CrawlTask]:
    return [task for task in tasks if task_matches_movie(task, movie_payload)]


def load_matchable_tasks(db: Session, owner_id: uuid.UUID) -> list[CrawlTask]:
    return list(
        db.scalars(
            select(CrawlTask)
            .options(selectinload(CrawlTask.urls))
            .where(
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(False),
            )
            .order_by(CrawlTask.created_at.asc(), CrawlTask.id.asc())
        ).all()
    )


def ensure_default_task(db: Session, owner_id: uuid.UUID) -> CrawlTask:
    existing = db.scalar(
        select(CrawlTask)
        .where(
            CrawlTask.owner_id == owner_id,
            CrawlTask.is_system.is_(True),
        )
        .order_by(CrawlTask.created_at.asc())
    )
    if existing is not None:
        return existing

    candidate = SYSTEM_TASK_NAME
    suffix = 2
    while db.scalar(
        select(CrawlTask.id).where(
            CrawlTask.owner_id == owner_id,
            CrawlTask.name == candidate,
        )
    ) is not None:
        candidate = f"{SYSTEM_TASK_NAME} ({suffix})"
        suffix += 1

    task = CrawlTask(
        owner_id=owner_id,
        name=candidate,
        storage_location=SYSTEM_STORAGE_LOCATION,
        is_skip=False,
        is_system=True,
    )
    db.add(task)
    db.flush()
    return task


def movie_match_payload(movie: object) -> dict:
    return {
        "code": getattr(movie, "code", "") or "",
        "actors": list(getattr(movie, "actors", None) or []),
        "tags": list(getattr(movie, "tags", None) or []),
        "maker": getattr(movie, "maker", "") or "",
        "director": getattr(movie, "director", "") or "",
        "series": getattr(movie, "series", "") or "",
        "source_name": getattr(movie, "source_name", "") or "",
    }


def merge_source_task_ids(movie: object, task_ids: list[uuid.UUID]) -> bool:
    existing = list(getattr(movie, "source_task_ids", None) or [])
    seen = {str(task_id) for task_id in existing}
    changed = False
    for task_id in task_ids:
        key = str(task_id)
        if key in seen:
            continue
        existing.append(task_id)
        seen.add(key)
        changed = True
    if changed:
        movie.source_task_ids = existing
    return changed
