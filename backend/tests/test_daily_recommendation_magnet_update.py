from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.modules.content.daily_recommendations import service
from shared.database.models.content import Movie, MovieMagnet


def _recommendation_row(*, movie_id, labels: list[str]) -> DailyRecommendation:
    today = date(2026, 12, 20)
    source_url = f"https://javdb.com/v/{uuid.uuid4().hex[:8]}"
    return DailyRecommendation(
        source_key=source_url,
        source_url=source_url,
        code="REFRESH-001",
        title="REFRESH-001 测试",
        cover="",
        rating=Decimal("4.50"),
        rating_count=10,
        release_date=today,
        tags=["含磁链"],
        labels=labels,
        event_date=today,
        fetched_date=today,
        page_number=1,
        position=1,
        is_active=True,
        movie_id=movie_id,
        saved_at=datetime(2026, 12, 20, 0, 1, tzinfo=timezone.utc),
    )


@pytest.mark.parametrize("labels", [["today_new"], ["yesterday_new"]])
def test_saved_new_recommendation_updates_magnets(
    db_session,
    test_user,
    monkeypatch,
    labels: list[str],
) -> None:
    movie = Movie(
        code="REFRESH-001",
        source_url="https://javdb.com/v/refresh001",
        source_name="旧标题",
    )
    old_magnet = MovieMagnet(
        movie=movie,
        magnet_url="magnet:?xt=urn:btih:old111",
        dedupe_key="old111",
        name="REFRESH-001-old.mp4",
        weight=1,
        selected=True,
    )
    db_session.add_all([movie, old_magnet])
    db_session.flush()
    row = _recommendation_row(movie_id=movie.id, labels=labels)
    db_session.add(row)
    db_session.commit()

    detail = {
        "source_name": "新标题",
        "code": "REFRESH-001",
        "cover": "https://example.test/cover.jpg",
        "release_date": "2026-12-20",
        "duration": 120,
        "director": "",
        "maker": "",
        "series": "",
        "rating": 4.8,
        "tags": ["剧情"],
        "actors": [],
        "magnets": [
            {
                "magnet": "magnet:?xt=urn:btih:new222",
                "name": "REFRESH-001-new-UC.mp4",
                "size": 2048.0,
                "size_text": "2GB",
                "tags": ["中文字幕"],
                "has_chinese_sub": True,
                "date": "2026-12-20",
            }
        ],
    }
    fetch_count = 0

    def fake_fetch(_spider, _row):
        nonlocal fetch_count
        fetch_count += 1
        return detail

    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", fake_fetch)

    service.save_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        spider=object(),
    )
    db_session.expire_all()

    assert fetch_count == 1
    refreshed_movie = db_session.scalar(select(Movie).where(Movie.code == "REFRESH-001"))
    assert refreshed_movie is not None
    magnets = list(refreshed_movie.magnets or [])
    new_magnet = next(
        magnet for magnet in magnets if "new222" in (magnet.magnet_url or "")
    )
    assert new_magnet.selected is True
    assert any("old111" in (magnet.magnet_url or "") for magnet in magnets)


def test_saved_first_recommendation_does_not_update_magnets(
    db_session,
    test_user,
    monkeypatch,
) -> None:
    movie = Movie(code="REFRESH-001", source_name="旧标题")
    row = _recommendation_row(movie_id=movie.id, labels=["today_first"])
    db_session.add_all([movie, row])
    db_session.commit()

    def should_not_fetch(_spider, _row):
        raise AssertionError("first-torrent recommendation should not refresh magnets")

    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", should_not_fetch)
    service.save_daily_recommendations(
        db_session,
        ids=[row.id],
        user_id=test_user.id,
        spider=object(),
    )

    assert row.movie_id == movie.id


def test_save_and_store_does_not_push_old_magnet_if_refresh_has_no_usable_link(db_session, test_user, monkeypatch):
    movie = Movie(code="REFRESH-001", source_name="old")
    db_session.add(movie)
    db_session.flush()
    row = _recommendation_row(movie_id=movie.id, labels=["today_new"])
    db_session.add(row)
    db_session.commit()
    monkeypatch.setattr(service, "_fetch_recommendation_movie_detail", lambda *_: {
        "code": movie.code, "source_name": "new",
        "magnets": [{"name": "REFRESH-001 LTX", "magnet": "", "size_text": "2GB"}],
    })
    class Storage:
        def create_batch_push(self, *_args):
            raise AssertionError("must not push old magnet after refresh failure")
    with pytest.raises(service.RecommendationFetchError, match="未提取到可推送链接"):
        service.save_and_store_daily_recommendations(
            db_session, ids=[row.id], user_id=test_user.id, storage_service=Storage(), spider=object(),
        )
