from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.models.storage_task import StorageMainTask
from backend.app.modules.content.daily_recommendations import router as recommendation_router
from backend.app.modules.content.daily_recommendations import service
from backend.tests.conftest import TestingSessionLocal
from shared.database.models.content import Movie


def _headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _seed_recommendation(
    *,
    code: str,
    labels: list[str],
    title: str,
    event_date: date,
    position: int,
    movie_id=None,
) -> uuid.UUID:
    session = TestingSessionLocal()
    row = DailyRecommendation(
        source_key=f"https://javdb.com/v/{code.lower()}",
        source_url=f"https://javdb.com/v/{code.lower()}",
        code=code,
        title=title,
        cover=f"https://c0.jdbstatic.com/covers/{code}.jpg",
        rating=None,
        rating_count=0,
        release_date=event_date,
        tags=["含磁链"] + [label for label in labels],
        labels=labels,
        event_date=event_date,
        fetched_date=service.local_today(),
        page_number=1,
        position=position,
        is_active=True,
        movie_id=movie_id,
    )
    session.add(row)
    session.commit()
    row_id = row.id
    session.close()
    return row_id


def test_list_daily_recommendations_filters_and_returns_counts(
    client: TestClient,
    admin_user,
) -> None:
    headers = _headers(client)
    today = service.local_today()
    _seed_recommendation(
        code="AAA-001",
        labels=["today_new"],
        title="今日新作",
        event_date=today,
        position=1,
    )
    _seed_recommendation(
        code="BBB-002",
        labels=["yesterday_first"],
        title="昨日首作",
        event_date=today - timedelta(days=1),
        position=2,
    )

    _seed_recommendation(
        code="CCC-003",
        labels=["yesterday_new"],
        title="前日新作",
        event_date=today - timedelta(days=2),
        position=1,
    )
    response = client.get("/api/content/daily-recommendations", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [row["code"] for row in body["rows"]] == ["AAA-001", "BBB-002", "CCC-003"]
    assert body["counts"]["today_new"] == 1
    assert body["counts"]["yesterday_first"] == 1
    assert body["counts"]["day_before_yesterday"] == 1
    assert body["last_refreshed_at"] is not None
    assert body["rows"][0]["label_texts"] == ["今日新种"]

    filtered = client.get(
        "/api/content/daily-recommendations?kind=yesterday_first",
        headers=headers,
    )
    assert filtered.status_code == 200
    assert [row["code"] for row in filtered.json()["rows"]] == ["BBB-002"]

    previous = client.get(
        "/api/content/daily-recommendations?kind=day_before_yesterday", headers=headers,
    )
    assert previous.status_code == 200
    assert [row["code"] for row in previous.json()["rows"]] == ["CCC-003"]
    assert previous.json()["rows"][0]["label_texts"] == ["前日新种"]

    searched = client.get(
        "/api/content/daily-recommendations?keyword=AAA",
        headers=headers,
    )
    assert [row["code"] for row in searched.json()["rows"]] == ["AAA-001"]

    invalid = client.get(
        "/api/content/daily-recommendations?kind=unknown",
        headers=headers,
    )
    assert invalid.status_code == 400


def test_refresh_endpoint_returns_summary_and_maps_conflicts(
    client: TestClient,
    admin_user,
    monkeypatch,
) -> None:
    headers = _headers(client)
    monkeypatch.setattr(
        recommendation_router,
        "refresh_daily_recommendations",
        lambda db: {"count": 3, "pages_fetched": 2, "today_count": 2, "yesterday_count": 1},
    )

    response = client.post("/api/content/daily-recommendations/refresh", headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["count"] == 3

    def busy(_db):
        raise service.RecommendationRefreshInProgress("正在刷新")

    monkeypatch.setattr(recommendation_router, "refresh_daily_recommendations", busy)
    conflict = client.post("/api/content/daily-recommendations/refresh", headers=headers)
    assert conflict.status_code == 409


def test_save_endpoint_links_existing_movie_and_handles_missing_ids(
    client: TestClient,
    admin_user,
) -> None:
    headers = _headers(client)
    session = TestingSessionLocal()
    movie = Movie(code="SAVE-API", source_name="库内影片")
    session.add(movie)
    session.commit()
    movie_id = movie.id
    session.close()
    row_id = _seed_recommendation(
        code="SAVE-API",
        labels=["today_new"],
        title="保存测试",
        event_date=service.local_today(),
        position=1,
        movie_id=None,
    )

    response = client.post(
        "/api/content/daily-recommendations/save",
        json={"ids": [str(row_id)]},
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["movie_ids"] == [str(movie_id)]
    assert data["rows"][0]["saved"] is True
    assert data["rows"][0]["movie_id"] == str(movie_id)

    missing = client.post(
        "/api/content/daily-recommendations/save",
        json={"ids": [str(uuid.uuid4())]},
        headers=headers,
    )
    assert missing.status_code == 404


def test_save_and_store_endpoint_creates_storage_task_and_links_row(
    client: TestClient,
    admin_user,
) -> None:
    headers = _headers(client)
    session = TestingSessionLocal()
    movie = Movie(code="STORE-API", source_name="创建存储任务")
    session.add(movie)
    session.commit()
    movie_id = movie.id
    session.close()
    row_id = _seed_recommendation(
        code="STORE-API",
        labels=["today_first"],
        title="存储测试",
        event_date=service.local_today(),
        position=1,
        movie_id=movie_id,
    )

    response = client.post(
        "/api/content/daily-recommendations/save-and-store",
        json={"ids": [str(row_id)]},
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()["data"]
    task_id = data["storage_task"]["id"]
    assert data["rows"][0]["storage_task_id"] == task_id
    assert data["movie_ids"] == [str(movie_id)]

    session = TestingSessionLocal()
    try:
        task = session.get(StorageMainTask, uuid.UUID(task_id))
        assert task is not None
        row = session.scalar(select(DailyRecommendation).where(DailyRecommendation.id == row_id))
        assert row is not None
        assert str(row.storage_task_id) == task_id
    finally:
        session.close()


def test_daily_magnet_refresh_queues_run_using_recommendation_source(client, admin_user, monkeypatch):
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.models.crawl_run import CrawlRunDetailTask

    headers = _headers(client)
    with TestingSessionLocal() as db:
        task = CrawlTask(name="source-task", storage_location="A", owner_id=admin_user.id)
        db.add(task)
        db.flush()
        movie = Movie(code="NITR-040", source_url="https://www.javbus.com/NITR-040",
                      source_name="Test", source_task_ids=[task.id])
        db.add(movie)
        db.flush()
        movie_id = movie.id
        db.commit()
    rec_id = _seed_recommendation(code="NITR-040", labels=["today_new"], title="Test",
                                  event_date=service.local_today(), position=1, movie_id=movie_id)
    enqueued = []
    monkeypatch.setattr("backend.app.modules.content.movies.magnet_refresh.get_runtime_state",
                        lambda: type("Runtime", (), {"enqueue_run": lambda self, run_id: enqueued.append(run_id)})())
    monkeypatch.setattr("backend.app.modules.content.movies.magnet_refresh.ensure_crawler_worker_started", lambda _: None)
    response = client.post("/api/content/daily-recommendations/magnet-refresh", json={"ids": [str(rec_id)]}, headers=headers)
    assert response.status_code == 201
    run = response.json()["data"]
    assert run["crawl_mode"] == "magnet_refresh" and run["status"] == "queued"
    assert enqueued == [run["id"]]
    with TestingSessionLocal() as db:
        detail = db.query(CrawlRunDetailTask).filter_by(run_id=uuid.UUID(run["id"])).one()
        assert detail.source_url == "https://javdb.com/v/nitr-040"
        from backend.app.modules.content.movies.magnet_refresh import _movie_detail_request
        assert _movie_detail_request(db.get(Movie, movie_id), detail).source == "javdb"


def test_daily_recommendations_chinese_subtitle_filter_composes_and_has_separate_cache(client, admin_user):
    headers = _headers(client)
    today = service.local_today()
    plain = _seed_recommendation(code="PLAIN-001", labels=["today_new"], title="普通磁链", event_date=today, position=1)
    chinese = _seed_recommendation(code="SUB-001", labels=["today_new"], title="中文字幕", event_date=today, position=2)
    previous = _seed_recommendation(code="SUB-002", labels=["yesterday_first"], title="历史字幕", event_date=today - timedelta(days=2), position=1)
    with TestingSessionLocal() as db:
        db.get(DailyRecommendation, plain).tags = ["含磁链", "中文字幕", "无中字"]
        db.get(DailyRecommendation, chinese).tags = ["含中字磁鏈"]
        db.get(DailyRecommendation, previous).tags = ["含中字磁链"]
        db.commit()

    base = "/api/content/daily-recommendations"
    unfiltered = client.get(base, headers=headers, params={"limit": 1}).json()
    assert unfiltered["total"] == 3
    assert unfiltered["rows"][0]["code"] == "PLAIN-001"
    # One response includes the exact-tag filtered view for immediate toggling.
    assert unfiltered["subtitle_view"]["total"] == 2
    assert unfiltered["subtitle_view"]["rows"][0]["code"] == "SUB-001"
    assert unfiltered["subtitle_view"]["counts"]["day_before_yesterday"] == 1

    filtered = client.get(base, headers=headers, params={"limit": 1, "has_chinese_sub": True}).json()
    assert filtered["total"] == filtered["all_total"] == 2
    assert filtered["rows"][0]["code"] == "SUB-001"
    assert filtered["counts"]["today_new"] == 1
    assert filtered["counts"]["day_before_yesterday"] == 1

    older = client.get(base, headers=headers, params={
        "has_chinese_sub": True, "kind": "day_before_yesterday", "keyword": "SUB",
    }).json()
    assert older["total"] == 1
    assert older["rows"][0]["code"] == "SUB-002"
    page2 = client.get(base, headers=headers, params={"limit": 1, "page": 2}).json()
    assert page2["subtitle_view"]["rows"][0]["code"] == "SUB-002"
    assert client.get(base, headers=headers, params={"limit": 1}).json()["total"] == 3
