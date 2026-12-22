from __future__ import annotations

import logging
import re
import threading
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.core.cache import cache_key, delete_prefix, read_json, write_json
from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.models.recommendation_ranking import RecommendationRankingItem
from backend.app.modules.content.movies.persistence import upsert_movie_with_magnets
from backend.app.modules.content.daily_recommendations.task_assignment import (
    ensure_default_task,
    load_matchable_tasks,
    match_tasks_for_movie,
    merge_source_task_ids,
    movie_match_payload,
)
from backend.app.modules.storage.tasks.schemas import StorageBatchPushRequest
from scraper.core.security import detect_access_state
from scraper.fetchers.site_fetcher import build_site_fetcher
from scraper.pipelines.movie_pipeline import MoviePipeline
from scraper.spiders.javdb.javdb_parser import parse_detail_page
from scraper.spiders.javdb.javdb_spider import JavdbSpider
from shared.database.models.content import Movie
from shared.common.download_links import is_supported_download_link

logger = logging.getLogger(__name__)

TZ = ZoneInfo("Asia/Shanghai")

RECOMMENDATION_RETENTION_DAYS = 3
DAILY_RECOMMENDATION_LIST_CACHE_TTL_SECONDS = 300
RANKING_LIST_CACHE_TTL_SECONDS = 300

DAILY_RECOMMENDATION_KINDS = (
    "today_new",
    "today_first",
    "yesterday_new",
    "yesterday_first",
    "day_before_yesterday",
)
DAILY_RECOMMENDATION_LABEL_TEXTS = {
    "today_new": "今日新种",
    "today_first": "今日首种",
    "yesterday_new": "昨日新种",
    "yesterday_first": "昨日首种",
    "day_before_yesterday": "前日推荐",
    "day_before_yesterday_new": "前日新种",
    "day_before_yesterday_first": "前日首种",
}
_TODAY_LABELS = {"today_new", "today_first"}
_MAGNET_UPDATE_LABELS = {"today_new", "yesterday_new", "day_before_yesterday_new"}
_SOURCE_LABELS = {"today_new", "today_first", "yesterday_new", "yesterday_first"}
_TAG_LABELS = {text: label for label, text in DAILY_RECOMMENDATION_LABEL_TEXTS.items()}
_TAG_LABELS.update({label: label for label in DAILY_RECOMMENDATION_LABEL_TEXTS})

_refresh_lock = threading.Lock()
_LIST_CACHE_PREFIX = cache_key("daily-recommendations", "list")
_RANKING_LIST_CACHE_PREFIX = cache_key("daily-recommendations", "rankings", "list")
_ranking_refresh_locks: dict[tuple[str, str], threading.Lock] = {}
_ranking_refresh_locks_guard = threading.Lock()

RANKING_TABS = ("playback", "top250", "ranking")
RANKING_PERIODS = ("daily", "weekly", "monthly")
RANKING_CATEGORIES = ("censored", "uncensored", "western", "fc2")
TOP250_MIN_YEAR = 2008
_RANKING_TAB_LABELS = {
    "playback": "热播榜",
    "top250": "TOP250",
    "ranking": "排行榜",
}


class RecommendationRefreshInProgress(RuntimeError):
    """Raised when a refresh is already running."""


class RecommendationFetchError(RuntimeError):
    """Raised when JavDB listing or detail fetching fails."""


def _list_cache_key(
    *,
    current_day: date,
    kind: str | None,
    keyword: str | None,
    has_chinese_sub: bool,
    page: int,
    limit: int,
) -> str:
    normalized_keyword = (keyword or "").strip().casefold()
    return cache_key(
        "daily-recommendations",
        "list",
        "three-day-v4",
        current_day.isoformat(),
        kind or "all",
        quote(normalized_keyword, safe="") or "all",
        "chinese-sub" if has_chinese_sub else "all-sub",
        page,
        limit,
    )


def invalidate_daily_recommendations_cache() -> None:
    """Drop cached daily recommendation list responses after any data change."""
    delete_prefix(_LIST_CACHE_PREFIX)
    delete_prefix(_RANKING_LIST_CACHE_PREFIX)


def _ranking_list_cache_key(
    *,
    tab: str,
    filter_key: str,
    keyword: str | None,
    page: int,
    limit: int,
) -> str:
    normalized_keyword = (keyword or "").strip().casefold()
    return cache_key(
        "daily-recommendations",
        "rankings",
        "list",
        "v1",
        tab,
        filter_key,
        quote(normalized_keyword, safe="") or "all",
        page,
        limit,
    )


def local_today(now: datetime | None = None) -> date:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    return moment.astimezone(TZ).date()


def is_refresh_in_progress() -> bool:
    return _refresh_lock.locked()


def _ranking_lock_for(tab: str, filter_key: str) -> threading.Lock:
    key = (tab, filter_key)
    with _ranking_refresh_locks_guard:
        lock = _ranking_refresh_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _ranking_refresh_locks[key] = lock
        return lock


def normalize_ranking_filter(
    *,
    tab: str,
    period: str | None = None,
    category: str | None = None,
    year: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Validate ranking tab filters and return a stable per-filter cache key."""
    if tab not in RANKING_TABS:
        raise ValueError(f"不支持的榜单类型: {tab}")

    if tab == "playback":
        selected_period = period or "daily"
        if selected_period not in RANKING_PERIODS:
            raise ValueError(f"不支持的榜单周期: {selected_period}")
        return selected_period, {"period": selected_period, "category": None, "year": None}

    if tab == "top250":
        if year is None or year == "":
            return "all", {"period": None, "category": None, "year": None}
        try:
            selected_year = int(year)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"不支持的 TOP250 年份: {year}") from exc
        if selected_year < TOP250_MIN_YEAR or selected_year > local_today().year:
            raise ValueError(f"不支持的 TOP250 年份: {year}")
        return f"year:{selected_year}", {
            "period": None,
            "category": None,
            "year": selected_year,
        }

    selected_period = period or "daily"
    if selected_period not in RANKING_PERIODS:
        raise ValueError(f"不支持的榜单周期: {selected_period}")
    selected_category = category or "censored"
    if selected_category not in RANKING_CATEGORIES:
        raise ValueError(f"不支持的排行榜类型: {selected_category}")
    return f"{selected_category}:{selected_period}", {
        "period": selected_period,
        "category": selected_category,
        "year": None,
    }


def _parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    match = re.search(r"\d{4}-\d{2}-\d{2}", str(value))
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(0))
    except ValueError:
        return None


def _parse_rating(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        rating = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if rating <= 0:
        return None
    return rating.quantize(Decimal("0.01"))


def _int_value(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _labels_for_day(row: DailyRecommendation, current_day: date) -> list[str]:
    age = (current_day - row.event_date).days
    if age < 0 or age >= RECOMMENDATION_RETENTION_DAYS:
        return []
    labels = [label for label in (row.labels or []) if label in DAILY_RECOMMENDATION_LABEL_TEXTS]
    if not labels:
        # Older versions removed labels at age two, but retained original JavDB tags.
        labels = [
            _TAG_LABELS[tag.replace("種", "种")]
            for tag in (row.tags or [])
            if isinstance(tag, str) and tag.replace("種", "种") in _TAG_LABELS
        ]
    if age == 0:
        return list(dict.fromkeys(label for label in labels if label in _SOURCE_LABELS))
    prefix = "yesterday" if age == 1 else "day_before_yesterday"
    mapped = [
        f"{prefix}_{label.rsplit('_', 1)[-1]}"
        for label in labels if label.endswith(("_new", "_first"))
    ]
    return list(dict.fromkeys(mapped)) or (["day_before_yesterday"] if age == 2 else [])


def _matches_kind(labels: list[str], kind: str) -> bool:
    if kind == "day_before_yesterday":
        return any(label.startswith("day_before_yesterday") for label in labels)
    return kind in labels


def serialize_daily_recommendation(row: DailyRecommendation, *, labels: list[str] | None = None) -> dict[str, Any]:
    raw_labels = list(getattr(row, "labels", None) or [])
    labels = labels if labels is not None else [
        label for label in raw_labels if label in DAILY_RECOMMENDATION_LABEL_TEXTS
    ]
    label_texts = [DAILY_RECOMMENDATION_LABEL_TEXTS[label] for label in labels]
    tags = [tag for tag in (getattr(row, "tags", None) or []) if isinstance(tag, str) and tag.replace("種", "种") not in _TAG_LABELS]
    tags = list(dict.fromkeys([*tags, *label_texts]))
    position = int(getattr(row, "position", 0) or 0)
    fetched_date = getattr(row, "fetched_date", None)
    if fetched_date is None:
        refreshed_at = getattr(row, "refreshed_at", None)
        fetched_date = refreshed_at.date() if isinstance(refreshed_at, datetime) else None
    event_date = getattr(row, "event_date", None) or fetched_date
    payload = {
        "id": str(row.id),
        "source_key": row.source_key,
        "source_url": row.source_url,
        "code": row.code or "",
        "title": row.title or "",
        "cover": row.cover or "",
        "rating": float(row.rating) if row.rating is not None else None,
        "rating_count": int(row.rating_count or 0),
        "release_date": _iso(row.release_date),
        "tags": tags,
        "labels": labels,
        "label_texts": label_texts,
        "event_date": _iso(event_date),
        "fetched_date": _iso(fetched_date),
        "page_number": int(row.page_number or 1),
        "position": position,
        "saved": row.movie_id is not None,
        "movie_id": str(row.movie_id) if row.movie_id else None,
        "saved_at": _iso(row.saved_at),
        "storage_task_id": str(row.storage_task_id) if row.storage_task_id else None,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }
    if hasattr(row, "tab"):
        payload["rank"] = position
        payload["tab"] = row.tab
    return payload


def rollover_recommendations(
    db: Session,
    *,
    today: date | None = None,
    commit: bool = True,
) -> dict[str, int]:
    """Keep the previous two days visible and deactivate only older rows."""
    current_day = today or local_today()
    transformed = 0
    deactivated = 0

    rows = db.scalars(
        select(DailyRecommendation).where(DailyRecommendation.event_date < current_day)
    ).all()
    for row in rows:
        old_labels = list(row.labels or [])
        mapped = _labels_for_day(row, current_day)
        if mapped:
            if mapped != old_labels or not row.is_active:
                transformed += 1
            row.labels = mapped
            row.is_active = True
        else:
            if old_labels or row.is_active:
                deactivated += 1
            row.labels = []
            row.is_active = False

    if commit:
        db.commit()
        invalidate_daily_recommendations_cache()
    else:
        db.flush()
    return {"transformed": transformed, "deactivated": deactivated}


def prune_daily_recommendations(
    db: Session,
    *,
    today: date | None = None,
    commit: bool = True,
) -> int:
    """Keep only today and the previous two calendar days."""
    current_day = today or local_today()
    cutoff = current_day - timedelta(days=RECOMMENDATION_RETENTION_DAYS - 1)
    removed = (
        db.query(DailyRecommendation)
        .filter(DailyRecommendation.event_date < cutoff)
        .delete(synchronize_session=False)
    )
    if commit:
        db.commit()
        invalidate_daily_recommendations_cache()
    else:
        db.flush()
    return int(removed or 0)


def _normalize_fetched_item(item: dict[str, Any], today: date) -> dict[str, Any] | None:
    labels = [
        label
        for label in (item.get("labels") or [])
        if isinstance(label, str) and label in _SOURCE_LABELS
    ]
    if not labels:
        return None

    source_url = str(item.get("source_url") or "").strip()
    source_key = str(item.get("source_key") or source_url).strip()
    if not source_url or not source_key:
        return None

    event_date = today if any(label in _TODAY_LABELS for label in labels) else today - timedelta(days=1)
    tags = [
        str(tag).strip()
        for tag in (item.get("tags") or [])
        if isinstance(tag, str) and str(tag).strip()
    ]
    return {
        "source_key": source_key,
        "source_url": source_url,
        "code": str(item.get("code") or "").strip(),
        "title": str(item.get("title") or "").strip(),
        "cover": str(item.get("cover") or "").strip(),
        "rating": _parse_rating(item.get("rating")),
        "rating_count": _int_value(item.get("rating_count"), 0),
        "release_date": _parse_date(item.get("release_date")),
        "tags": tags,
        "labels": list(dict.fromkeys(labels)),
        "event_date": event_date,
        "fetched_date": today,
        "page_number": max(1, _int_value(item.get("page_number"), 1)),
        "position": max(0, _int_value(item.get("position"), 0)),
        "is_active": True,
    }


def _linked_movies(db: Session, codes: set[str], urls: set[str]) -> tuple[dict[str, uuid.UUID], dict[str, uuid.UUID]]:
    conditions = []
    if codes:
        conditions.append(Movie.code.in_(codes))
    if urls:
        conditions.append(Movie.source_url.in_(urls))
    if not conditions:
        return {}, {}

    movies = db.scalars(select(Movie).where(or_(*conditions))).all()
    by_code = {movie.code: movie.id for movie in movies if movie.code}
    by_url = {movie.source_url: movie.id for movie in movies if movie.source_url}
    return by_code, by_url


def _match_list_movies(db: Session, result: dict[str, Any]) -> dict[str, Any]:
    """Resolve library membership even when recommendation metadata is cached."""
    rows = [*result["rows"], *result.get("subtitle_view", {}).get("rows", [])]
    by_code, by_url = _linked_movies(
        db, {row["code"] for row in rows if row["code"]},
        {row["source_url"] for row in rows if row["source_url"]},
    )
    for row in rows:
        movie_id = by_code.get(row["code"]) or by_url.get(row["source_url"])
        row["movie_id"] = str(movie_id) if movie_id else None
        row["saved"] = movie_id is not None
    return result


def _refresh_locked(
    db: Session,
    *,
    today: date,
    spider: Any,
    max_pages: int,
    page_delay_seconds: float,
) -> dict[str, Any]:
    try:
        crawl_result = spider.collect_daily_recommendations(
            max_pages=max_pages,
            page_delay_seconds=page_delay_seconds,
        )
    except Exception as exc:
        raise RecommendationFetchError(f"获取 JavDB 每日推荐失败: {exc}") from exc

    raw_items = crawl_result.get("items") if isinstance(crawl_result, dict) else []
    pages_fetched = _int_value(
        crawl_result.get("pages_fetched") if isinstance(crawl_result, dict) else 0,
        0,
    )

    documents: list[dict[str, Any]] = []
    seen_documents: set[tuple[date, str]] = set()
    for index, item in enumerate(raw_items or [], 1):
        if not isinstance(item, dict):
            continue
        document = _normalize_fetched_item(item, today)
        if document is None:
            continue
        if document["position"] <= 0:
            document["position"] = index
        identity = (document["event_date"], document["source_key"])
        if identity in seen_documents:
            continue
        seen_documents.add(identity)
        documents.append(document)

    yesterday = today - timedelta(days=1)
    try:
        rollover_recommendations(db, today=today, commit=False)

        existing_rows = db.scalars(
            select(DailyRecommendation).where(
                DailyRecommendation.event_date.in_([today, yesterday])
            )
        ).all()
        existing_map = {
            (row.event_date, row.source_key): row
            for row in existing_rows
        }
        codes = {doc["code"] for doc in documents if doc["code"]}
        urls = {doc["source_url"] for doc in documents if doc["source_url"]}
        movie_by_code, movie_by_url = _linked_movies(db, codes, urls)

        seen_by_day: dict[date, set[str]] = {today: set(), yesterday: set()}
        for index, document in enumerate(documents, 1):
            event_date = document["event_date"]
            source_key = document["source_key"]
            seen_by_day.setdefault(event_date, set()).add(source_key)
            row = existing_map.get((event_date, source_key))

            if row is None:
                row = DailyRecommendation(
                    event_date=event_date,
                    source_key=source_key,
                    position=document["position"] or index,
                )
                db.add(row)
                existing_map[(event_date, source_key)] = row
            if not row.movie_id:
                row.movie_id = movie_by_code.get(document["code"]) or movie_by_url.get(document["source_url"])

            row.source_url = document["source_url"]
            row.code = document["code"]
            row.title = document["title"]
            row.cover = document["cover"]
            row.rating = document["rating"]
            row.rating_count = document["rating_count"]
            row.release_date = document["release_date"]
            row.tags = document["tags"]
            row.labels = document["labels"]
            row.fetched_date = document["fetched_date"]
            row.page_number = document["page_number"]
            row.position = document["position"] or index
            row.is_active = True

        stale_ids = [
            row.id
            for (event_date, source_key), row in existing_map.items()
            if source_key not in seen_by_day.get(event_date, set())
            and row in existing_rows
        ]
        if stale_ids:
            db.query(DailyRecommendation).filter(
                DailyRecommendation.id.in_(stale_ids)
            ).delete(synchronize_session=False)

        prune_daily_recommendations(db, today=today, commit=False)
        db.commit()
        invalidate_daily_recommendations_cache()
    except Exception:
        db.rollback()
        raise

    today_count = sum(1 for doc in documents if doc["event_date"] == today)
    yesterday_count = sum(1 for doc in documents if doc["event_date"] == yesterday)
    logger.info(
        "Daily recommendations refreshed: items=%d pages=%d today=%d yesterday=%d",
        len(documents),
        pages_fetched,
        today_count,
        yesterday_count,
    )
    return {
        "count": len(documents),
        "pages_fetched": pages_fetched,
        "today_count": today_count,
        "yesterday_count": yesterday_count,
        "last_refreshed_at": datetime.now(TZ).isoformat(),
    }


def refresh_daily_recommendations(
    db: Session,
    *,
    today: date | None = None,
    spider: Any = None,
    max_pages: int = 50,
    page_delay_seconds: float = 0.3,
) -> dict[str, Any]:
    if not _refresh_lock.acquire(blocking=False):
        raise RecommendationRefreshInProgress("每日推荐正在刷新，请稍后再试")
    try:
        active_spider = spider or JavdbSpider(build_site_fetcher("javdb"))
        return _refresh_locked(
            db,
            today=today or local_today(),
            spider=active_spider,
            max_pages=max_pages,
            page_delay_seconds=page_delay_seconds,
        )
    finally:
        _refresh_lock.release()


def _has_chinese_subtitle(tags: list[str] | None) -> bool:
    # Only the explicit JavDB recommendation badge is included.
    return any(
        isinstance(tag, str) and tag.strip().replace("鏈", "链") == "含中字磁链"
        for tag in tags or []
    )


def list_daily_recommendations(
    db: Session,
    *,
    today: date | None = None,
    kind: str | None = None,
    keyword: str | None = None,
    has_chinese_sub: bool = False,
    page: int = 1,
    limit: int = 24,
) -> dict[str, Any]:
    if kind is not None and kind not in DAILY_RECOMMENDATION_KINDS:
        raise ValueError(f"不支持的推荐类型: {kind}")

    current_day = today or local_today()
    cache_key_value = _list_cache_key(
        current_day=current_day,
        kind=kind,
        keyword=keyword,
        has_chinese_sub=has_chinese_sub,
        page=page,
        limit=limit,
    )
    cached = read_json(cache_key_value)
    if cached is not None:
        return _match_list_movies(db, cached)

    cutoff = current_day - timedelta(days=RECOMMENDATION_RETENTION_DAYS - 1)
    rows = db.scalars(
        select(DailyRecommendation).where(
            or_(DailyRecommendation.is_active.is_(True), DailyRecommendation.event_date == cutoff),
            DailyRecommendation.event_date >= cutoff,
            DailyRecommendation.event_date <= current_day,
        )
    ).all()
    ordered = sorted(
        rows,
        key=lambda row: (
            row.event_date == cutoff,
            row.position if row.position and row.position > 0 else 10**9,
            str(row.id),
        ),
    )

    labels_by_id = {row.id: _labels_for_day(row, current_day) for row in ordered}
    ordered = [row for row in ordered if labels_by_id[row.id]]
    refreshed = max((row.updated_at for row in ordered if row.updated_at is not None), default=None)
    subtitle_rows = [row for row in ordered if _has_chinese_subtitle(row.tags)]
    safe_page = max(1, page)
    safe_limit = max(1, limit)
    start = (safe_page - 1) * safe_limit
    needle = (keyword or "").strip().casefold()

    def build_view(view_rows: list[DailyRecommendation]) -> dict[str, Any]:
        counts = {label: 0 for label in DAILY_RECOMMENDATION_KINDS}
        for row in view_rows:
            for kind_name in counts:
                if _matches_kind(labels_by_id[row.id], kind_name):
                    counts[kind_name] += 1
        filtered = []
        for row in view_rows:
            if kind is not None and not _matches_kind(labels_by_id[row.id], kind):
                continue
            if needle and needle not in f"{row.title or ''} {row.code or ''}".casefold():
                continue
            filtered.append(row)
        page_rows = filtered[start : start + safe_limit]
        return {
            "rows": [serialize_daily_recommendation(row, labels=labels_by_id[row.id]) for row in page_rows],
            "total": len(filtered),
            "all_total": len(view_rows),
            "page": safe_page,
            "limit": safe_limit,
            "counts": counts,
            "last_refreshed_at": _iso(refreshed),
        }

    if has_chinese_sub:
        result = build_view(subtitle_rows)
    else:
        # The browser receives both paginated views from one database read.
        # Toggling the switch on the current page needs no second request.
        result = build_view(ordered)
        result["subtitle_view"] = build_view(subtitle_rows)
    write_json(
        cache_key_value,
        result,
        ttl_seconds=DAILY_RECOMMENDATION_LIST_CACHE_TTL_SECONDS,
    )
    return _match_list_movies(db, result)


def _normalize_ranking_item(
    item: dict[str, Any],
    *,
    refreshed_at: datetime,
) -> dict[str, Any] | None:
    source_url = str(item.get("source_url") or "").strip()
    source_key = str(item.get("source_key") or source_url).strip()
    if not source_url or not source_key:
        return None
    tags = [
        str(tag).strip()
        for tag in (item.get("tags") or [])
        if isinstance(tag, str) and str(tag).strip()
    ]
    return {
        "source_key": source_key,
        "source_url": source_url,
        "code": str(item.get("code") or "").strip(),
        "title": str(item.get("title") or "").strip(),
        "cover": str(item.get("cover") or "").strip(),
        "rating": _parse_rating(item.get("rating")),
        "rating_count": _int_value(item.get("rating_count"), 0),
        "release_date": _parse_date(item.get("release_date")),
        "tags": list(dict.fromkeys(tags)),
        "page_number": max(1, _int_value(item.get("page_number"), 1)),
        "position": max(0, _int_value(item.get("position"), 0)),
        "refreshed_at": refreshed_at,
    }


def _refresh_ranking_locked(
    db: Session,
    *,
    tab: str,
    filter_key: str,
    period: str | None,
    category: str | None,
    year: int | None,
    spider: Any,
    max_pages: int | None,
    page_delay_seconds: float,
) -> dict[str, Any]:
    label = _RANKING_TAB_LABELS[tab]
    collect_kwargs: dict[str, Any] = {
        "tab": tab,
        "period": period or "daily",
        "category": category or "censored",
        "year": year,
        "page_delay_seconds": page_delay_seconds,
    }
    if max_pages is not None:
        collect_kwargs["max_pages"] = max_pages
    try:
        crawl_result = spider.collect_ranking_recommendations(**collect_kwargs)
    except Exception as exc:
        raise RecommendationFetchError(f"获取 JavDB {label}失败: {exc}") from exc

    raw_items = crawl_result.get("items") if isinstance(crawl_result, dict) else []
    pages_fetched = _int_value(
        crawl_result.get("pages_fetched") if isinstance(crawl_result, dict) else 0,
        0,
    )
    refreshed_at = datetime.now(TZ)
    documents: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    for index, item in enumerate(raw_items or [], 1):
        if not isinstance(item, dict):
            continue
        document = _normalize_ranking_item(item, refreshed_at=refreshed_at)
        if document is None:
            continue
        if document["position"] <= 0:
            document["position"] = index
        if document["source_key"] in seen_sources:
            continue
        seen_sources.add(document["source_key"])
        documents.append(document)

    try:
        existing_rows = db.scalars(
            select(RecommendationRankingItem).where(
                RecommendationRankingItem.tab == tab,
                RecommendationRankingItem.filter_key == filter_key,
            )
        ).all()
        existing_map = {row.source_key: row for row in existing_rows}
        codes = {doc["code"] for doc in documents if doc["code"]}
        urls = {doc["source_url"] for doc in documents if doc["source_url"]}
        movie_by_code, movie_by_url = _linked_movies(db, codes, urls)
        seen_documents: set[str] = set()

        for index, document in enumerate(documents, 1):
            source_key = document["source_key"]
            seen_documents.add(source_key)
            row = existing_map.get(source_key)
            if row is None:
                row = RecommendationRankingItem(
                    tab=tab,
                    filter_key=filter_key,
                    source_key=source_key,
                    position=document["position"] or index,
                )
                db.add(row)
                existing_map[source_key] = row
            if row.movie_id is None:
                row.movie_id = movie_by_code.get(document["code"]) or movie_by_url.get(
                    document["source_url"]
                )

            row.source_url = document["source_url"]
            row.code = document["code"]
            row.title = document["title"]
            row.cover = document["cover"]
            row.rating = document["rating"]
            row.rating_count = document["rating_count"]
            row.release_date = document["release_date"]
            row.tags = document["tags"]
            row.page_number = document["page_number"]
            row.position = document["position"] or index
            row.refreshed_at = document["refreshed_at"]

        stale_ids = [
            row.id
            for source_key, row in existing_map.items()
            if source_key not in seen_documents and row in existing_rows
        ]
        if stale_ids:
            db.query(RecommendationRankingItem).filter(
                RecommendationRankingItem.id.in_(stale_ids)
            ).delete(synchronize_session=False)

        db.commit()
        delete_prefix(_RANKING_LIST_CACHE_PREFIX)
    except Exception:
        db.rollback()
        raise

    return {
        "count": len(documents),
        "pages_fetched": pages_fetched,
        "last_refreshed_at": refreshed_at.isoformat(),
        "tab": tab,
    }


def refresh_ranking_recommendations(
    db: Session,
    *,
    tab: str,
    period: str | None = None,
    category: str | None = None,
    year: int | None = None,
    spider: Any = None,
    max_pages: int | None = None,
    page_delay_seconds: float = 0.3,
    wait_for_lock: bool = False,
    wait_seconds: float = 45.0,
) -> dict[str, Any]:
    """Fetch one ranking tab/filter from JavDB and atomically replace its snapshot."""
    filter_key, normalized = normalize_ranking_filter(
        tab=tab,
        period=period,
        category=category,
        year=year,
    )
    label = _RANKING_TAB_LABELS[tab]
    lock = _ranking_lock_for(tab, filter_key)
    if wait_for_lock:
        acquired = lock.acquire(timeout=wait_seconds)
    else:
        acquired = lock.acquire(blocking=False)
    if not acquired:
        raise RecommendationRefreshInProgress(f"{label}正在刷新，请稍后再试")
    try:
        active_spider = spider or JavdbSpider(build_site_fetcher("javdb"))
        return _refresh_ranking_locked(
            db,
            tab=tab,
            filter_key=filter_key,
            period=normalized["period"],
            category=normalized["category"],
            year=normalized["year"],
            spider=active_spider,
            max_pages=max_pages,
            page_delay_seconds=page_delay_seconds,
        )
    finally:
        lock.release()


def list_ranking_recommendations(
    db: Session,
    *,
    tab: str,
    period: str | None = None,
    category: str | None = None,
    year: int | None = None,
    keyword: str | None = None,
    page: int = 1,
    limit: int = 24,
    spider: Any = None,
    auto_refresh: bool = True,
    max_pages: int | None = None,
    page_delay_seconds: float = 0.3,
) -> dict[str, Any]:
    filter_key, _normalized = normalize_ranking_filter(
        tab=tab,
        period=period,
        category=category,
        year=year,
    )
    safe_page = max(1, page)
    safe_limit = max(1, limit)
    cache_key_value = _ranking_list_cache_key(
        tab=tab,
        filter_key=filter_key,
        keyword=keyword,
        page=safe_page,
        limit=safe_limit,
    )
    cached = read_json(cache_key_value)
    if cached is not None:
        return _match_list_movies(db, cached)

    def load_rows() -> list[RecommendationRankingItem]:
        return list(
            db.scalars(
                select(RecommendationRankingItem)
                .where(
                    RecommendationRankingItem.tab == tab,
                    RecommendationRankingItem.filter_key == filter_key,
                )
                .order_by(
                    RecommendationRankingItem.position.asc(),
                    RecommendationRankingItem.id.asc(),
                )
            ).all()
        )

    rows = load_rows()
    if not rows and auto_refresh:
        refresh_ranking_recommendations(
            db,
            tab=tab,
            period=period,
            category=category,
            year=year,
            spider=spider,
            max_pages=max_pages,
            page_delay_seconds=page_delay_seconds,
            wait_for_lock=True,
        )
        rows = load_rows()

    refreshed = max(
        (row.refreshed_at for row in rows if row.refreshed_at is not None),
        default=None,
    )
    needle = (keyword or "").strip().casefold()
    filtered = [
        row
        for row in rows
        if not needle or needle in f"{row.title or ''} {row.code or ''}".casefold()
    ]
    start = (safe_page - 1) * safe_limit
    page_rows = filtered[start : start + safe_limit]
    result = {
        "rows": [serialize_daily_recommendation(row) for row in page_rows],
        "total": len(filtered),
        "all_total": len(rows),
        "page": safe_page,
        "limit": safe_limit,
        "last_refreshed_at": _iso(refreshed),
        "tab": tab,
    }
    if rows:
        write_json(
            cache_key_value,
            result,
            ttl_seconds=RANKING_LIST_CACHE_TTL_SECONDS,
        )
    return _match_list_movies(db, result)


def _fetch_recommendation_movie_detail(spider: Any, row: DailyRecommendation) -> dict[str, Any]:
    try:
        page = spider.fetch(row.source_url)
    except Exception as exc:
        raise RecommendationFetchError(f"获取 JavDB 详情失败: {exc}") from exc
    access_state = detect_access_state(page)
    if not access_state.ok:
        raise RecommendationFetchError(f"获取 JavDB 详情失败: {access_state.message}")
    return parse_detail_page(page)


def _build_movie_document(row: DailyRecommendation, detail: dict[str, Any]) -> dict[str, Any]:
    release_date = _parse_date(detail.get("release_date")) or row.release_date
    detail_rating = detail.get("rating")
    rating = detail_rating
    if rating in (None, "", 0, 0.0):
        rating = float(row.rating) if row.rating is not None else None

    document = dict(detail)
    document.update(
        {
            "source_url": row.source_url,
            "source_name": detail.get("source_name") or row.title,
            "code": detail.get("code") or row.code,
            "cover": detail.get("cover") or row.cover,
            "release_date": release_date,
            "rating": rating,
            "source_task_ids": [],
            "source_task_url_ids": [],
        }
    )
    return document


def _load_rows_in_order(
    db: Session,
    ids: list[uuid.UUID],
) -> list[DailyRecommendation | RecommendationRankingItem]:
    unique_ids = list(dict.fromkeys(ids))
    if not unique_ids:
        raise ValueError("请选择推荐条目")
    daily_rows = db.scalars(
        select(DailyRecommendation).where(DailyRecommendation.id.in_(unique_ids))
    ).all()
    ranking_rows = db.scalars(
        select(RecommendationRankingItem).where(
            RecommendationRankingItem.id.in_(unique_ids)
        )
    ).all()
    by_id = {row.id: row for row in [*daily_rows, *ranking_rows]}
    if len(by_id) != len(unique_ids):
        raise LookupError("推荐条目不存在或已过期")
    return [by_id[row_id] for row_id in unique_ids]


def _labels_for_row(
    row: DailyRecommendation | RecommendationRankingItem,
    current_day: date,
) -> list[str]:
    if isinstance(row, DailyRecommendation):
        return list(row.labels or _labels_for_day(row, current_day))
    return []


def queue_recommendation_magnet_refresh(db: Session, *, ids: list[uuid.UUID], user_id: uuid.UUID):
    """Retain JavDB recommendation source while using the normal crawler queue."""
    from backend.app.modules.content.movies.magnet_refresh import create_magnet_refresh_run

    rows = _load_rows_in_order(db, ids)
    source_urls: dict[uuid.UUID, str] = {}
    by_code, by_url = _linked_movies(
        db, {row.code for row in rows if row.code},
        {row.source_url for row in rows if row.source_url},
    )
    for row in rows:
        movie_id = by_code.get(row.code) or by_url.get(row.source_url)
        if movie_id is None:
            raise ValueError("仅电影库中已存在的推荐支持更新")
        source_urls.setdefault(movie_id, row.source_url)
    return create_magnet_refresh_run(db, user_id, list(source_urls), source_urls=source_urls)

def save_daily_recommendations(
    db: Session,
    *,
    ids: list[uuid.UUID],
    user_id: uuid.UUID,
    spider: Any = None,
) -> list[DailyRecommendation]:
    rows = _load_rows_in_order(db, ids)
    active_spider = spider or JavdbSpider(build_site_fetcher("javdb"))
    now = datetime.now(TZ)
    matchable_tasks = load_matchable_tasks(db, user_id)
    default_task = None
    current_day = local_today(now)

    try:
        for row in rows:
            movie = db.get(Movie, row.movie_id) if row.movie_id else None
            if movie is None and row.code:
                movie = db.scalar(select(Movie).where(Movie.code == row.code))
            if movie is None and row.source_url:
                movie = db.scalar(select(Movie).where(Movie.source_url == row.source_url))

            should_update_magnets = (
                movie is not None
                and row.movie_id is not None
                and any(
                    label in _MAGNET_UPDATE_LABELS
                    for label in _labels_for_row(row, current_day)
                )
            )

            if movie is None or should_update_magnets:
                detail = _fetch_recommendation_movie_detail(active_spider, row)
                cleaned = MoviePipeline().process_item(_build_movie_document(row, detail))
                if not cleaned:
                    raise RecommendationFetchError("获取 JavDB 详情失败: 详情解析结果为空")
                if should_update_magnets and not any(
                    is_supported_download_link(item.get("magnet") or item.get("magnet_url"))
                    for item in (cleaned.get("magnets") or []) if isinstance(item, dict)
                ):
                    raise RecommendationFetchError("磁力更新未提取到可推送链接，已保留旧数据，未创建推送任务")
                matched = match_tasks_for_movie(matchable_tasks, cleaned)
                if matched:
                    task_ids = [task.id for task in matched]
                elif movie is None or not (movie.source_task_ids or []):
                    if default_task is None:
                        default_task = ensure_default_task(db, user_id)
                    task_ids = [default_task.id]
                else:
                    task_ids = []
                cleaned["source_task_ids"] = task_ids
                cleaned["source_task_url_ids"] = []
                movie_id = upsert_movie_with_magnets(db, cleaned)
            else:
                matched = match_tasks_for_movie(matchable_tasks, movie_match_payload(movie))
                if matched:
                    merge_source_task_ids(movie, [task.id for task in matched])
                elif not (movie.source_task_ids or []):
                    if default_task is None:
                        default_task = ensure_default_task(db, user_id)
                    merge_source_task_ids(movie, [default_task.id])
                movie_id = movie.id

            row.movie_id = movie_id
            row.saved_at = row.saved_at or now

        db.commit()
        invalidate_daily_recommendations_cache()
    except Exception:
        db.rollback()
        raise

    for row in rows:
        db.refresh(row)
    return rows


def save_and_store_daily_recommendations(
    db: Session,
    *,
    ids: list[uuid.UUID],
    user_id: uuid.UUID,
    storage_service: Any,
    spider: Any = None,
) -> dict[str, Any]:
    rows = save_daily_recommendations(
        db,
        ids=ids,
        user_id=user_id,
        spider=spider,
    )
    movie_ids: list[uuid.UUID] = []
    for row in rows:
        if row.movie_id is not None and row.movie_id not in movie_ids:
            movie_ids.append(row.movie_id)
    if not movie_ids:
        raise ValueError("没有可存储的影片")

    task = storage_service.create_batch_push(
        StorageBatchPushRequest(movie_ids=movie_ids, storage_mode="single"),
        user_id,
    )
    task_id = getattr(task, "id", None)
    if task_id is not None:
        for row in rows:
            row.storage_task_id = task_id
        db.commit()
        invalidate_daily_recommendations_cache()
        for row in rows:
            db.refresh(row)

    serialized_task = None
    to_response = getattr(storage_service, "to_main_response", None)
    if callable(to_response):
        serialized_task = to_response(task)

    return {
        "rows": [serialize_daily_recommendation(row) for row in rows],
        "movie_ids": [str(movie_id) for movie_id in movie_ids],
        "storage_task": serialized_task,
    }
