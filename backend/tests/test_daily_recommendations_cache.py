from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.modules.content.daily_recommendations import service
from backend.tests.conftest import TestingSessionLocal
from shared.database.models.content import Movie


def _headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _make_row(*, today: date, code: str, labels: list[str], title: str = "缓存标题") -> DailyRecommendation:
    source_url = f"https://javdb.com/v/{code.lower()}"
    return DailyRecommendation(
        source_key=source_url,
        source_url=source_url,
        code=code,
        title=title,
        cover="",
        rating=Decimal("4.20"),
        rating_count=10,
        release_date=today,
        tags=["含磁链"],
        labels=labels,
        event_date=today,
        fetched_date=today,
        page_number=1,
        position=1,
        is_active=True,
    )


def test_daily_recommendation_list_uses_cache_and_invalidates_after_save(
    client: TestClient,
    admin_user,
) -> None:
    headers = _headers(client)
    today = service.local_today()
    session = TestingSessionLocal()
    movie = Movie(code="CACHE-001", source_name="缓存测试影片")
    row = _make_row(today=today, code="CACHE-001", labels=["today_first"])
    session.add(row)
    session.commit()
    row_id = row.id
    session.close()

    first = client.get("/api/content/daily-recommendations", headers=headers)
    assert first.status_code == 200
    assert first.json()["rows"][0]["title"] == "缓存标题"
    assert first.json()["rows"][0]["saved"] is False

    session = TestingSessionLocal()
    changed = session.get(DailyRecommendation, row_id)
    changed.title = "数据库新标题"
    session.add(movie)
    session.commit()
    session.close()

    cached = client.get("/api/content/daily-recommendations", headers=headers)
    assert cached.status_code == 200
    assert cached.json()["rows"][0]["title"] == "缓存标题"
    assert cached.json()["rows"][0]["saved"] is True

    different_query = client.get(
        "/api/content/daily-recommendations?kind=today_first",
        headers=headers,
    )
    assert different_query.status_code == 200
    assert different_query.json()["rows"][0]["title"] == "数据库新标题"

    saved = client.post(
        "/api/content/daily-recommendations/save",
        json={"ids": [str(row_id)]},
        headers=headers,
    )
    assert saved.status_code == 200

    refreshed = client.get("/api/content/daily-recommendations", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["rows"][0]["title"] == "数据库新标题"
    assert refreshed.json()["rows"][0]["saved"] is True


def test_refresh_invalidates_cached_daily_recommendation_list(db_session) -> None:
    today = date(2026, 12, 20)
    old_row = _make_row(today=today, code="OLD-CACHE-001", labels=["today_new"], title="旧缓存")
    db_session.add(old_row)
    db_session.commit()
    first = service.list_daily_recommendations(db_session, today=today, limit=24)
    assert [item["code"] for item in first["rows"]] == ["OLD-CACHE-001"]

    class FakeSpider:
        def collect_daily_recommendations(self, **_kwargs):
            return {
                "items": [
                    {
                        "source_key": "https://javdb.com/v/new-cache-002",
                        "source_url": "https://javdb.com/v/new-cache-002",
                        "code": "NEW-CACHE-002",
                        "title": "刷新后标题",
                        "labels": ["today_new"],
                        "position": 1,
                    },
                ],
                "pages_fetched": 1,
            }

    service.refresh_daily_recommendations(
        db_session,
        today=today,
        spider=FakeSpider(),
        page_delay_seconds=0,
    )
    refreshed = service.list_daily_recommendations(db_session, today=today, limit=24)

    assert [item["code"] for item in refreshed["rows"]] == ["NEW-CACHE-002"]
