from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from backend.app.models.crawl_task import CrawlTask, CrawlTaskUrl
from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.modules.content.daily_recommendations import service
from backend.app.modules.crawler.tasks.service import CrawlerTaskService
from backend.app.modules.storage.tasks.target_locations import resolve_target_locations
from shared.database.models.content import Movie


def _recommendation_row(**overrides) -> DailyRecommendation:
    today = date(2026, 12, 20)
    source_url = overrides.pop("source_url", f"https://javdb.com/v/{uuid.uuid4().hex[:8]}")
    defaults = {
        "source_key": source_url,
        "source_url": source_url,
        "code": "CEAD-123",
        "title": "CEAD-123 测试",
        "cover": "",
        "rating": Decimal("4.50"),
        "rating_count": 10,
        "release_date": today,
        "tags": ["含磁链"],
        "labels": ["today_first"],
        "event_date": today,
        "fetched_date": today,
        "page_number": 1,
        "position": 1,
        "is_active": True,
    }
    defaults.update(overrides)
    return DailyRecommendation(**defaults)


def _detail(**overrides) -> dict:
    detail = {
        "source_name": "详情测试",
        "code": "CEAD-123",
        "cover": "https://example.test/cover.jpg",
        "release_date": "2026-12-20",
        "duration": 120,
        "director": "测试导演",
        "maker": "MOODYZ",
        "series": "某系列",
        "rating": 4.5,
        "tags": ["熟女"],
        "actors": ["蜜美杏"],
        "magnets": [
            {
                "magnet": "magnet:?xt=urn:btih:abc123",
                "name": "CEAD-123.mp4",
                "size": 1024.0,
                "size_text": "1GB",
                "tags": ["中文字幕"],
                "has_chinese_sub": True,
                "date": "2026-12-20",
            }
        ],
    }
    detail.update(overrides)
    return detail


def _add_task(
    db,
    owner_id,
    *,
    name: str,
    storage_location: str,
    url_type: str,
    url_name: str,
    is_system: bool = False,
) -> CrawlTask:
    task = CrawlTask(
        owner_id=owner_id,
        name=name,
        storage_location=storage_location,
        is_skip=False,
        is_system=is_system,
    )
    task.urls = [
        CrawlTaskUrl(
            position=0,
            url=f"https://javdb.com/{url_type}/{uuid.uuid4().hex[:6]}",
            url_type=url_type,
            final_url=f"https://javdb.com/{url_type}/{uuid.uuid4().hex[:6]}",
            source="javdb",
            url_name=url_name,
        )
    ]
    db.add(task)
    db.flush()
    return task


def _system_tasks(db, owner_id) -> list[CrawlTask]:
    return list(
        db.scalars(
            select(CrawlTask).where(
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(True),
            )
        ).all()
    )


def test_save_without_matching_task_creates_hidden_daily_recommendation_task(
    db_session,
    test_user,
    monkeypatch,
) -> None:
    row = _recommendation_row()
    db_session.add(row)
    db_session.commit()
    monkeypatch.setattr(
        service,
        "_fetch_recommendation_movie_detail",
        lambda _spider, _row: _detail(),
    )

    service.save_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        spider=object(),
    )

    movie = db_session.scalar(select(Movie).where(Movie.code == "CEAD-123"))
    assert movie is not None
    systems = _system_tasks(db_session, test_user.id)
    assert len(systems) == 1
    default_task = systems[0]
    assert default_task.name == "每日推荐"
    assert default_task.storage_location == "每日推荐"
    assert [str(task_id) for task_id in movie.source_task_ids] == [str(default_task.id)]

    task_service = CrawlerTaskService(db_session)
    listed = task_service.list_tasks(test_user.id, page=1, size=20)
    assert listed["total"] == 0
    assert listed["rows"] == []
    assert task_service.task_dict(test_user.id) == []

    assert resolve_target_locations(
        db_session,
        movie,
        source="batch",
        selected_storage_location=None,
        storage_mode="single",
    ) == ["每日推荐"]


def test_save_uses_all_matching_tasks_instead_of_default_task(
    db_session,
    test_user,
    monkeypatch,
) -> None:
    actor_task = _add_task(
        db_session,
        test_user.id,
        name="演员任务",
        storage_location="演员目录",
        url_type="actors",
        url_name="蜜美杏, 别名",
    )
    code_task = _add_task(
        db_session,
        test_user.id,
        name="CEAD",
        storage_location="番号目录",
        url_type="video_codes",
        url_name="CEAD",
    )
    maker_task = _add_task(
        db_session,
        test_user.id,
        name="片商任务",
        storage_location="片商目录",
        url_type="makers",
        url_name="MOODYZ",
    )
    series_task = _add_task(
        db_session,
        test_user.id,
        name="系列任务",
        storage_location="系列目录",
        url_type="series",
        url_name="某系列",
    )
    tag_task = _add_task(
        db_session,
        test_user.id,
        name="标签任务",
        storage_location="标签目录",
        url_type="tags",
        url_name="熟女",
    )
    _add_task(
        db_session,
        test_user.id,
        name="不匹配任务",
        storage_location="不匹配目录",
        url_type="actors",
        url_name="其他演员",
    )
    row = _recommendation_row()
    db_session.add(row)
    db_session.commit()
    monkeypatch.setattr(
        service,
        "_fetch_recommendation_movie_detail",
        lambda _spider, _row: _detail(),
    )

    service.save_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        spider=object(),
    )

    movie = db_session.scalar(select(Movie).where(Movie.code == "CEAD-123"))
    assert movie is not None
    expected_ids = {
        str(actor_task.id),
        str(code_task.id),
        str(maker_task.id),
        str(series_task.id),
        str(tag_task.id),
    }
    assert {str(task_id) for task_id in movie.source_task_ids} == expected_ids
    assert _system_tasks(db_session, test_user.id) == []
    assert set(
        resolve_target_locations(
            db_session,
            movie,
            source="batch",
            selected_storage_location=None,
            storage_mode="multiple",
        )
    ) == {"演员目录", "番号目录", "片商目录", "系列目录", "标签目录"}


def test_existing_movie_without_tasks_gets_default_task(
    db_session,
    test_user,
    monkeypatch,
) -> None:
    movie = Movie(code="OLD-001", source_name="已有影片")
    row = _recommendation_row(code="OLD-001", source_url="https://javdb.com/v/old001")
    db_session.add_all([movie, row])
    db_session.commit()

    def should_not_fetch(_spider, _row):
        raise AssertionError("existing movie should not fetch detail")

    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", should_not_fetch)
    service.save_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        spider=object(),
    )
    db_session.expire_all()

    refreshed = db_session.get(Movie, movie.id)
    systems = _system_tasks(db_session, test_user.id)
    assert len(systems) == 1
    assert [str(task_id) for task_id in refreshed.source_task_ids] == [str(systems[0].id)]


def test_normal_tasks_remain_visible_when_system_task_exists(
    db_session,
    test_user,
) -> None:
    normal = _add_task(
        db_session,
        test_user.id,
        name="普通任务",
        storage_location="普通目录",
        url_type="actors",
        url_name="演员",
    )
    _add_task(
        db_session,
        test_user.id,
        name="每日推荐",
        storage_location="每日推荐",
        url_type="actors",
        url_name="隐藏",
        is_system=True,
    )
    db_session.commit()

    service_ = CrawlerTaskService(db_session)
    listed = service_.list_tasks(test_user.id, page=1, size=20)
    assert listed["total"] == 1
    assert [row["id"] for row in listed["rows"]] == [str(normal.id)]
    assert service_.task_dict(test_user.id) == [{"id": str(normal.id), "name": "普通任务"}]
