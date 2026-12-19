from __future__ import annotations

import uuid

from shared.database.models.content import Movie
from backend.app.models.crawl_task import CrawlTask
from backend.app.modules.content.movies.serializers import serialize_movie


def test_movie_detail_serializes_source_tasks_including_hidden_system_task(db_session, test_user) -> None:
    normal_task = CrawlTask(
        owner_id=test_user.id,
        name="Madonna",
        storage_location="Madonna",
        is_system=False,
    )
    system_task = CrawlTask(
        owner_id=test_user.id,
        name="每日推荐",
        storage_location="每日推荐",
        is_system=True,
    )
    db_session.add_all([normal_task, system_task])
    db_session.flush()
    movie = Movie(
        code="ROE-589",
        source_name="测试影片",
        source_task_ids=[uuid.uuid4(), normal_task.id, system_task.id],
    )
    db_session.add(movie)
    db_session.flush()

    payload = serialize_movie(movie, db=db_session, include_source_tasks=True)

    assert payload["source_tasks"] == [
        {
            "id": str(normal_task.id),
            "name": "Madonna",
            "is_system": False,
        },
        {
            "id": str(system_task.id),
            "name": "每日推荐",
            "is_system": True,
        },
    ]
    assert payload["source_task_names"] == ["Madonna", "每日推荐"]
