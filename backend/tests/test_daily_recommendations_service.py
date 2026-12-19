from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.modules.content.daily_recommendations import service
from backend.app.modules.content.daily_recommendations.service import (
    RecommendationFetchError,
    prune_daily_recommendations,
    refresh_daily_recommendations,
    rollover_recommendations,
    save_and_store_daily_recommendations,
    save_daily_recommendations,
)
from shared.database.models.content import Movie, MovieMagnet


def _make_row(**overrides) -> DailyRecommendation:
    today = overrides.pop("event_date", date(2026, 12, 19))
    source_url = overrides.pop("source_url", f"https://javdb.com/v/{uuid.uuid4().hex[:8]}")
    defaults = {
        "source_key": source_url,
        "source_url": source_url,
        "code": f"CODE-{uuid.uuid4().hex[:4]}",
        "title": "测试标题",
        "cover": "https://c0.jdbstatic.com/covers/test.jpg",
        "rating": Decimal("4.37"),
        "rating_count": 10,
        "release_date": today,
        "tags": ["含磁链", "今日新种"],
        "labels": ["today_new"],
        "event_date": today,
        "fetched_date": today,
        "page_number": 1,
        "position": 1,
        "is_active": True,
    }
    defaults.update(overrides)
    return DailyRecommendation(**defaults)


def test_rollover_moves_labels_and_keeps_previous_two_days(db_session) -> None:
    today = date(2026, 12, 19)
    yesterday = today - timedelta(days=1)
    today_row = _make_row(event_date=today, labels=["today_new"])
    yesterday_row = _make_row(event_date=yesterday, labels=["today_new", "today_first"])
    older_row = _make_row(event_date=today - timedelta(days=2), labels=["yesterday_new"])
    db_session.add_all([today_row, yesterday_row, older_row])
    db_session.commit()

    result = rollover_recommendations(db_session, today=today)
    db_session.expire_all()

    assert result["transformed"] == 2
    assert db_session.get(DailyRecommendation, today_row.id).labels == ["today_new"]
    rolled = db_session.get(DailyRecommendation, yesterday_row.id)
    assert rolled.labels == ["yesterday_new", "yesterday_first"]
    assert rolled.is_active is True
    old = db_session.get(DailyRecommendation, older_row.id)
    assert old.labels == ["day_before_yesterday_new"]
    assert old.is_active is True

    second = rollover_recommendations(db_session, today=today)
    assert second["transformed"] == 0


def test_prune_daily_recommendations_keeps_three_calendar_days(db_session) -> None:
    today = date(2026, 12, 19)
    rows = [
        _make_row(event_date=today - timedelta(days=days_ago), labels=[])
        for days_ago in range(4)
    ]
    db_session.add_all(rows)
    db_session.commit()

    removed = prune_daily_recommendations(db_session, today=today)

    assert removed == 1
    remaining = db_session.scalars(select(DailyRecommendation.event_date)).all()
    assert set(remaining) == {today, today - timedelta(days=1), today - timedelta(days=2)}


class FakeSpider:
    def __init__(self, items: list[dict], pages_fetched: int = 2) -> None:
        self.items = items
        self.pages_fetched = pages_fetched
        self.calls: list[dict] = []

    def collect_daily_recommendations(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        return {"items": list(self.items), "pages_fetched": self.pages_fetched}


def test_refresh_upserts_reconciles_prunes_and_preserves_saved_state(db_session) -> None:
    today = date(2026, 12, 19)
    yesterday = today - timedelta(days=1)
    movie = Movie(code="AAA-001", source_url="https://javdb.com/v/aaa111", source_name="旧标题")
    db_session.add(movie)
    db_session.flush()
    saved_at = datetime(2026, 12, 19, 1, 2, 3, tzinfo=timezone.utc)
    existing = _make_row(
        source_url="https://javdb.com/v/aaa111",
        code="AAA-001",
        title="旧标题",
        labels=["today_new"],
        event_date=today,
        movie_id=movie.id,
        saved_at=saved_at,
    )
    stale = _make_row(
        source_url="https://javdb.com/v/stale1",
        code="STALE-001",
        labels=["yesterday_new"],
        event_date=yesterday,
    )
    expired = _make_row(
        source_url="https://javdb.com/v/old111",
        code="OLD-001",
        labels=[],
        is_active=False,
        event_date=today - timedelta(days=3),
    )
    retained = _make_row(
        source_url="https://javdb.com/v/history111",
        code="HISTORY-001",
        labels=["yesterday_first"],
        event_date=today - timedelta(days=2),
    )
    db_session.add_all([existing, stale, expired, retained])
    db_session.commit()

    items = [
        {
            "source_key": "https://javdb.com/v/aaa111",
            "source_url": "https://javdb.com/v/aaa111",
            "code": "AAA-001",
            "title": "新标题",
            "cover": "https://c0.jdbstatic.com/covers/11/aaa111.jpg",
            "rating": 4.5,
            "rating_count": 20,
            "release_date": "2026-12-19",
            "tags": ["含磁链", "今日新种"],
            "labels": ["today_new"],
            "page_number": 1,
            "position": 1,
        },
        {
            "source_key": "https://javdb.com/v/bbb222",
            "source_url": "https://javdb.com/v/bbb222",
            "code": "BBB-002",
            "title": "昨日首作",
            "cover": "https://c0.jdbstatic.com/covers/22/bbb222.jpg",
            "rating": 4.0,
            "rating_count": 17,
            "release_date": "2026-12-18",
            "tags": ["含磁链", "昨日首种"],
            "labels": ["yesterday_first"],
            "page_number": 2,
            "position": 2,
        },
        {
            "source_key": "https://javdb.com/v/ccc333",
            "source_url": "https://javdb.com/v/ccc333",
            "code": "CCC-003",
            "title": "今日首作",
            "cover": "https://c0.jdbstatic.com/covers/33/ccc333.jpg",
            "rating": 0.0,
            "rating_count": 0,
            "release_date": "",
            "tags": ["今日首种"],
            "labels": ["today_first"],
            "page_number": 2,
            "position": 3,
        },
    ]
    spider = FakeSpider(items)

    result = refresh_daily_recommendations(
        db_session,
        today=today,
        spider=spider,
        max_pages=9,
        page_delay_seconds=0,
    )
    db_session.expire_all()

    assert result["count"] == 3
    assert result["pages_fetched"] == 2
    assert result["today_count"] == 2
    assert result["yesterday_count"] == 1
    assert spider.calls[0]["max_pages"] == 9

    rows = db_session.scalars(select(DailyRecommendation)).all()
    by_url = {row.source_url: row for row in rows}
    assert set(by_url) == {
        "https://javdb.com/v/aaa111",
        "https://javdb.com/v/bbb222",
        "https://javdb.com/v/ccc333",
        "https://javdb.com/v/history111",
    }
    assert by_url["https://javdb.com/v/history111"].labels == ["day_before_yesterday_first"]
    assert by_url["https://javdb.com/v/history111"].is_active is True
    updated = by_url["https://javdb.com/v/aaa111"]
    assert updated.title == "新标题"
    assert updated.movie_id == movie.id
    assert updated.saved_at is not None
    assert updated.saved_at.replace(tzinfo=timezone.utc) == saved_at
    assert updated.is_active is True
    assert by_url["https://javdb.com/v/bbb222"].event_date == yesterday
    assert by_url["https://javdb.com/v/bbb222"].labels == ["yesterday_first"]
    assert by_url["https://javdb.com/v/ccc333"].event_date == today
    assert by_url["https://javdb.com/v/ccc333"].rating is None


def test_refresh_failure_keeps_existing_rows(db_session) -> None:
    today = date(2026, 12, 19)
    existing = _make_row(event_date=today, title="保留")
    db_session.add(existing)
    db_session.commit()

    class FailingSpider:
        def collect_daily_recommendations(self, **kwargs) -> dict:
            raise RuntimeError("blocked")

    with pytest.raises(RecommendationFetchError):
        refresh_daily_recommendations(db_session, today=today, spider=FailingSpider())

    db_session.expire_all()
    row = db_session.get(DailyRecommendation, existing.id)
    assert row is not None
    assert row.title == "保留"


def test_save_recommendation_fetches_detail_and_persists_movie_with_magnets(
    db_session,
    test_user,
    monkeypatch,
) -> None:
    today = date(2026, 12, 19)
    row = _make_row(event_date=today, code="SAVE-001", source_url="https://javdb.com/v/save001")
    db_session.add(row)
    db_session.commit()

    detail = {
        "source_name": "详情标题",
        "code": "SAVE-001",
        "cover": "https://c0.jdbstatic.com/covers/sa/save001.jpg",
        "release_date": "2026-12-19",
        "duration": 120,
        "director": "导演",
        "maker": "片商",
        "series": "",
        "rating": 4.37,
        "tags": ["剧情"],
        "actors": ["演员"],
        "magnets": [
            {
                "magnet": "magnet:?xt=urn:btih:abc123",
                "name": "SAVE-001.mp4",
                "size": 1024.0,
                "size_text": "1GB",
                "tags": ["中文字幕"],
                "has_chinese_sub": True,
                "date": "2026-12-19",
            }
        ],
    }
    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", lambda _spider, _row: detail)

    saved = save_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        spider=object(),
    )

    assert len(saved) == 1
    assert saved[0].movie_id is not None
    assert saved[0].saved_at is not None
    movie = db_session.get(Movie, saved[0].movie_id)
    assert movie is not None
    assert movie.source_name == "详情标题"
    assert len(movie.magnets) == 1
    assert movie.magnets[0].magnet_url.startswith("magnet:?")


def test_save_existing_movie_does_not_fetch_detail(db_session, test_user, monkeypatch) -> None:
    today = date(2026, 12, 19)
    movie = Movie(code="EXIST-001", source_name="已有影片")
    row = _make_row(event_date=today, code="EXIST-001", source_url="https://javdb.com/v/exist001")
    db_session.add_all([movie, row])
    db_session.commit()

    def fail_fetch(_spider, _row):
        raise AssertionError("existing movie should not fetch detail")

    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", fail_fetch)
    saved = save_daily_recommendations(db_session, ids=[row.id], user_id=test_user.id, spider=object())

    assert saved[0].movie_id == movie.id
    assert saved[0].saved_at is not None


def test_save_and_store_creates_one_storage_task_for_selected_movies(db_session, test_user) -> None:
    today = date(2026, 12, 19)
    movie = Movie(code="STORE-001", source_name="待存储")
    row = _make_row(event_date=today, code="STORE-001", source_url="https://javdb.com/v/store001")
    db_session.add_all([movie, row])
    db_session.commit()

    task_id = uuid.uuid4()

    class FakeTask:
        id = task_id

    class FakeStorageService:
        def __init__(self) -> None:
            self.body = None
            self.user_id = None

        def create_batch_push(self, body, user_id):
            self.body = body
            self.user_id = user_id
            return FakeTask()

        def to_main_response(self, task):
            return {"id": str(task.id), "status": "queued"}

    storage = FakeStorageService()
    result = save_and_store_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        storage_service=storage,
        spider=object(),
    )
    db_session.expire_all()

    assert storage.body.movie_ids == [movie.id]
    assert storage.user_id == test_user.id
    assert result["movie_ids"] == [str(movie.id)]
    assert result["storage_task"]["id"] == str(task_id)
    stored_row = db_session.get(DailyRecommendation, row.id)
    assert stored_row.storage_task_id == task_id


def test_previous_two_days_list_restores_legacy_inactive_rows_and_filters_before_pagination(db_session):
    today = date(2026, 12, 19)
    current = _make_row(event_date=today, code="NEW-001", position=1)
    legacy = _make_row(event_date=today - timedelta(days=2), code="OLD-001", labels=[],
                       tags=["含磁链", "昨日首种"], is_active=False, position=1)
    unknown = _make_row(event_date=today - timedelta(days=2), code="OLD-002", labels=[],
                        tags=["含磁链"], is_active=False, position=2)
    expired = _make_row(event_date=today - timedelta(days=3), code="STALE-001", position=1)
    db_session.add_all([current, legacy, unknown, expired])
    db_session.commit()

    result = service.list_daily_recommendations(db_session, today=today)
    assert [row["code"] for row in result["rows"]] == ["NEW-001", "OLD-001", "OLD-002"]
    assert result["counts"]["day_before_yesterday"] == 2
    assert result["rows"][1]["labels"] == ["day_before_yesterday_first"]
    assert "前日首种" in result["rows"][1]["tags"]
    assert "昨日首种" not in result["rows"][1]["tags"]
    assert result["rows"][2]["labels"] == ["day_before_yesterday"]
    filtered = service.list_daily_recommendations(db_session, today=today, kind="day_before_yesterday", page=2, limit=1)
    assert filtered["total"] == 2
    assert filtered["rows"][0]["code"] == "OLD-002"

    rollover_recommendations(db_session, today=today)
    assert legacy.is_active and legacy.labels == ["day_before_yesterday_first"]
    assert unknown.is_active and unknown.labels == ["day_before_yesterday"]
    assert not expired.is_active
