from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core import cache as cache_module
from backend.app.models.recommendation_ranking import RecommendationRankingItem
from backend.app.modules.content.daily_recommendations import router as recommendation_router
from backend.app.modules.content.daily_recommendations import service
from backend.tests.conftest import TestingSessionLocal
from shared.database.models.content import Movie


def _item(
    code: str,
    *,
    position: int,
    title: str | None = None,
    saved_code: str | None = None,
) -> dict:
    source_url = f"https://javdb.com/v/{code.lower()}"
    return {
        "source_key": source_url,
        "source_url": source_url,
        "code": saved_code or code,
        "title": f"{saved_code or code} {title or f'{code} 标题'}",
        "cover": f"https://c0.jdbstatic.com/covers/{code.lower()}.jpg",
        "rating": 4.5,
        "rating_count": 120,
        "release_date": "2026-12-19",
        "tags": ["含中字磁链"],
        "labels": [],
        "page_number": 1,
        "position": position,
    }


class FakeRankingSpider:
    def __init__(self, *responses: dict) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def collect_ranking_recommendations(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        if len(self.responses) == 1:
            return self.responses[0]
        return self.responses.pop(0)


def _response(items: list[dict], pages_fetched: int = 1) -> dict:
    return {"items": items, "pages_fetched": pages_fetched, "stop_reason": "no_items"}


def test_refresh_ranking_recommendations_persists_replaces_and_isolates_filters(
    db_session,
) -> None:
    movie = Movie(code="RANK-001", source_name="已有影片")
    db_session.add(movie)
    db_session.commit()
    spider = FakeRankingSpider(
        _response(
            [
                _item("RANK-001", position=1),
                _item("RANK-002", position=2, title="第二部"),
            ],
            pages_fetched=3,
        ),
        _response([_item("RANK-003", position=3)], pages_fetched=1),
    )

    summary = service.refresh_ranking_recommendations(
        db_session,
        tab="top250",
        year=2025,
        spider=spider,
    )
    assert summary["count"] == 2
    assert summary["pages_fetched"] == 3
    assert spider.calls[0]["tab"] == "top250"
    assert spider.calls[0]["year"] == 2025

    listed = service.list_ranking_recommendations(
        db_session,
        tab="top250",
        year=2025,
        auto_refresh=False,
    )
    assert [row["code"] for row in listed["rows"]] == ["RANK-001", "RANK-002"]
    assert [row["rank"] for row in listed["rows"]] == [1, 2]
    assert listed["rows"][0]["saved"] is True
    assert listed["rows"][0]["movie_id"] == str(movie.id)
    assert listed["rows"][1]["saved"] is False
    assert listed["tab"] == "top250"
    assert listed["last_refreshed_at"] is not None

    other_filter = service.refresh_ranking_recommendations(
        db_session,
        tab="top250",
        spider=FakeRankingSpider(_response([_item("ALL-001", position=1)])),
    )
    assert other_filter["count"] == 1
    playback = service.refresh_ranking_recommendations(
        db_session,
        tab="playback",
        period="weekly",
        spider=FakeRankingSpider(_response([_item("HOT-001", position=1)])),
    )
    assert playback["count"] == 1

    replaced = service.refresh_ranking_recommendations(
        db_session,
        tab="top250",
        year=2025,
        spider=FakeRankingSpider(_response([_item("RANK-003", position=3)])),
    )
    assert replaced["count"] == 1
    refreshed = service.list_ranking_recommendations(
        db_session,
        tab="top250",
        year=2025,
        auto_refresh=False,
    )
    assert [row["code"] for row in refreshed["rows"]] == ["RANK-003"]
    assert [row["code"] for row in service.list_ranking_recommendations(
        db_session, tab="top250", auto_refresh=False
    )["rows"]] == ["ALL-001"]
    assert [row["code"] for row in service.list_ranking_recommendations(
        db_session, tab="playback", period="weekly", auto_refresh=False
    )["rows"]] == ["HOT-001"]


def test_list_ranking_recommendations_auto_refreshes_paginates_and_searches(
    db_session,
) -> None:
    spider = FakeRankingSpider(
        _response(
            [
                _item("HOT-001", position=1, title="Alpha"),
                _item("HOT-002", position=2, title="Beta"),
                _item("HOT-003", position=3, title="Gamma"),
            ],
            pages_fetched=1,
        )
    )

    second_page = service.list_ranking_recommendations(
        db_session,
        tab="playback",
        period="daily",
        page=2,
        limit=2,
        spider=spider,
    )
    assert second_page["total"] == 3
    assert [row["code"] for row in second_page["rows"]] == ["HOT-003"]
    assert second_page["rows"][0]["rank"] == 3
    assert len(spider.calls) == 1
    assert spider.calls[0]["period"] == "daily"

    cached = service.list_ranking_recommendations(
        db_session,
        tab="playback",
        period="daily",
        page=1,
        limit=24,
        spider=spider,
    )
    assert [row["code"] for row in cached["rows"]] == ["HOT-001", "HOT-002", "HOT-003"]
    assert len(spider.calls) == 1

    searched = service.list_ranking_recommendations(
        db_session,
        tab="playback",
        period="daily",
        keyword="beta",
        auto_refresh=False,
    )
    assert [row["code"] for row in searched["rows"]] == ["HOT-002"]
    assert searched["total"] == 1
    assert searched["all_total"] == 3


def test_list_ranking_recommendations_validates_filters(db_session) -> None:
    with pytest.raises(ValueError):
        service.list_ranking_recommendations(db_session, tab="unknown", auto_refresh=False)
    with pytest.raises(ValueError):
        service.list_ranking_recommendations(db_session, tab="ranking", category="bad", auto_refresh=False)
    with pytest.raises(ValueError):
        service.list_ranking_recommendations(db_session, tab="top250", year=2007, auto_refresh=False)


def test_ranking_list_uses_redis_cache_and_invalidates_after_refresh(db_session) -> None:
    first_spider = FakeRankingSpider(_response([_item("CACHE-001", position=1, title="缓存标题")]))
    service.refresh_ranking_recommendations(
        db_session,
        tab="ranking",
        category="censored",
        period="daily",
        spider=first_spider,
    )
    first = service.list_ranking_recommendations(
        db_session,
        tab="ranking",
        category="censored",
        period="daily",
        auto_refresh=False,
    )
    assert first["rows"][0]["title"] == "CACHE-001 缓存标题"
    cache = cache_module.get_redis()
    assert any("daily-recommendations:rankings:list" in key for key in cache.store)

    row = db_session.scalar(
        select(RecommendationRankingItem).where(RecommendationRankingItem.code == "CACHE-001")
    )
    assert row is not None
    row.title = "CACHE-001 数据库新标题"
    db_session.commit()
    cached = service.list_ranking_recommendations(
        db_session,
        tab="ranking",
        category="censored",
        period="daily",
        auto_refresh=False,
    )
    assert cached["rows"][0]["title"] == "CACHE-001 缓存标题"

    service.refresh_ranking_recommendations(
        db_session,
        tab="ranking",
        category="censored",
        period="daily",
        spider=FakeRankingSpider(_response([_item("CACHE-001", position=1, title="刷新标题")])),
    )
    refreshed = service.list_ranking_recommendations(
        db_session,
        tab="ranking",
        category="censored",
        period="daily",
        auto_refresh=False,
    )
    assert refreshed["rows"][0]["title"] == "CACHE-001 刷新标题"


def _headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_ranking_endpoints_list_refresh_and_validate_filters(
    client: TestClient,
    admin_user,
    monkeypatch,
) -> None:
    headers = _headers(client)
    fake_spider = FakeRankingSpider(
        _response(
            [
                _item("TOP-001", position=1, title="第一"),
                _item("TOP-002", position=2, title="第二"),
            ],
            pages_fetched=2,
        ),
        _response([_item("TOP-003", position=1)], pages_fetched=1),
    )
    monkeypatch.setattr(service, "JavdbSpider", lambda _fetcher: fake_spider)

    response = client.get(
        "/api/content/daily-recommendations/rankings",
        params={"tab": "top250", "year": 2025, "page": 1, "limit": 1},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [row["code"] for row in body["rows"]] == ["TOP-001"]
    assert body["rows"][0]["rank"] == 1
    assert body["tab"] == "top250"
    assert body["last_refreshed_at"] is not None
    assert len(fake_spider.calls) == 1

    refreshed = client.post(
        "/api/content/daily-recommendations/rankings/refresh",
        json={"tab": "top250", "year": 2025},
        headers=headers,
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["data"]["count"] == 1
    assert refreshed.json()["data"]["pages_fetched"] == 1

    invalid = client.get(
        "/api/content/daily-recommendations/rankings",
        params={"tab": "ranking", "category": "invalid"},
        headers=headers,
    )
    assert invalid.status_code == 400

    busy = recommendation_router.RecommendationRefreshInProgress("正在刷新")
    monkeypatch.setattr(
        recommendation_router,
        "refresh_ranking_recommendations",
        lambda *args, **kwargs: (_ for _ in ()).throw(busy),
    )
    conflict = client.post(
        "/api/content/daily-recommendations/rankings/refresh",
        json={"tab": "playback", "period": "daily"},
        headers=headers,
    )
    assert conflict.status_code == 409


def test_ranking_rows_save_and_store_through_existing_daily_endpoints(
    client: TestClient,
    admin_user,
    monkeypatch,
) -> None:
    from backend.tests.test_storage_runtime_redis import FakeRedis
    from backend.app.modules.storage.runtime.redis_state import StorageRuntimeState

    runtime_redis = FakeRedis()
    monkeypatch.setattr("backend.app.core.dependencies.get_redis", lambda: runtime_redis)
    headers = _headers(client)
    fake_spider = FakeRankingSpider(
        _response([_item("SAVE-RANK-001", position=1)], pages_fetched=1)
    )
    with TestingSessionLocal() as db:
        service.refresh_ranking_recommendations(db, tab="ranking", category="censored", spider=fake_spider)
        row = service.list_ranking_recommendations(
            db, tab="ranking", category="censored", auto_refresh=False
        )["rows"][0]
    row_id = row["id"]
    detail = {
        "source_name": "榜单详情",
        "code": "SAVE-RANK-001",
        "cover": "https://c0.jdbstatic.com/covers/save.jpg",
        "release_date": "2026-12-19",
        "duration": 120,
        "director": "导演",
        "maker": "片商",
        "series": "",
        "rating": 4.5,
        "tags": ["剧情"],
        "actors": ["演员"],
        "magnets": [
            {
                "magnet": "magnet:?xt=urn:btih:rank123",
                "name": "SAVE-RANK-001.mp4",
                "size": 1024.0,
                "size_text": "1GB",
                "tags": ["中文字幕"],
                "has_chinese_sub": True,
                "date": "2026-12-19",
            }
        ],
    }
    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", lambda _spider, _row: detail)
    monkeypatch.setattr(service, "JavdbSpider", lambda _fetcher: object())

    saved = client.post(
        "/api/content/daily-recommendations/save",
        json={"ids": [row_id]},
        headers=headers,
    )
    assert saved.status_code == 200
    data = saved.json()["data"]
    assert data["rows"][0]["saved"] is True
    assert data["rows"][0]["rank"] == 1
    assert data["movie_ids"]

    stored = client.post(
        "/api/content/daily-recommendations/save-and-store",
        json={"ids": [row_id]},
        headers=headers,
    )
    assert stored.status_code == 200
    stored_data = stored.json()["data"]
    assert stored_data["storage_task"]["id"]
    assert stored_data["rows"][0]["storage_task_id"] == stored_data["storage_task"]["id"]
    assert runtime_redis.lists[StorageRuntimeState.QUEUE_KEY] == [
        stored_data["storage_task"]["id"]
    ]

    with TestingSessionLocal() as db:
        movie = db.query(Movie).filter_by(code="SAVE-RANK-001").one()
        assert str(movie.id) == stored_data["movie_ids"][0]
