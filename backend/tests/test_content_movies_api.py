import uuid
from datetime import date
from decimal import Decimal
from http import HTTPStatus

from fastapi.testclient import TestClient

from shared.database.models.content import Movie, MovieFilter, MovieMagnet
from backend.tests.conftest import TestingSessionLocal
from backend.app.modules.content.movies import filter_config


def auth_headers(client: TestClient, admin_user) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


TASK_ID_A = uuid.uuid4()
TASK_ID_B = uuid.uuid4()
TASK_ID_C = uuid.uuid4()


def seed_movie() -> str:
    session = TestingSessionLocal()
    movie = Movie(
        code="AAA-001",
        source_url="https://javdb.com/v/aaa",
        source_name="测试电影",
        release_date=date(2026, 1, 1),
        duration=120,
        rating=Decimal("4.5"),
        actors=["演员A"],
        tags=["标签A"],
        source_task_ids=[TASK_ID_A],
        cover="https://example.com/cover.jpg",
    )
    session.add(movie)
    session.flush()
    session.add(MovieMagnet(movie_id=movie.id, magnet_url="magnet:?xt=urn:btih:abc", dedupe_key="abc", name="磁力A"))
    session.commit()
    movie_id = str(movie.id)
    session.close()
    return movie_id


def test_list_movies_search_and_source_task(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    seed_movie()

    response = client.get(f"/api/content/movies?keyword=AAA&source_task_id={TASK_ID_A}", headers=headers)

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["total"] == 1
    assert body["rows"][0]["code"] == "AAA-001"
    assert str(TASK_ID_A) in body["rows"][0]["source_task_ids"]
    assert "scraping_status" in body["rows"][0]
    assert "scraping_folder" in body["rows"][0]
    assert "scraping_checked_at" in body["rows"][0]


def test_list_movies_omits_detail_only_fields(client: TestClient, admin_user) -> None:
    """List responses stay slim: magnets/raw_detail/source_task_url_ids are detail-only."""
    headers = auth_headers(client, admin_user)
    movie_id = seed_movie()

    response = client.get("/api/content/movies", headers=headers)

    assert response.status_code == HTTPStatus.OK
    row = response.json()["rows"][0]
    assert "magnets" not in row
    assert "raw_detail" not in row
    assert "source_task_url_ids" not in row
    # The fields the list UI relies on must remain.
    assert row["code"] == "AAA-001"
    assert row["id"] == row["_id"]
    assert "storage_status" in row
    assert "storage_summary" in row

    # The detail endpoint still returns the full payload.
    detail = client.get(f"/api/content/movies/{movie_id}", headers=headers)
    assert detail.status_code == HTTPStatus.OK
    assert detail.json()["data"]["magnets"][0]["magnet_url"].startswith("magnet:")
    assert "raw_detail" in detail.json()["data"]


def test_list_movies_accepts_page_size_up_to_cap(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)

    accepted = client.get("/api/content/movies?limit=300", headers=headers)
    assert accepted.status_code == HTTPStatus.OK

    rejected = client.get("/api/content/movies?limit=301", headers=headers)
    assert rejected.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_get_movie_detail_includes_magnets(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    movie_id = seed_movie()

    response = client.get(f"/api/content/movies/{movie_id}", headers=headers)

    assert response.status_code == HTTPStatus.OK
    data = response.json()["data"]
    assert data["id"] == movie_id
    assert data["magnets"][0]["magnet_url"].startswith("magnet:")


def test_movie_filter_config_persists_to_database(client: TestClient, admin_user, monkeypatch, tmp_path) -> None:
    headers = auth_headers(client, admin_user)
    config_path = tmp_path / "movie_filter_config.json"
    monkeypatch.setattr(filter_config, "FILTER_CONFIG_PATH", config_path)

    initial = client.get("/api/content/movies/filter-config", headers=headers)
    assert initial.status_code == HTTPStatus.OK
    assert initial.json()["data"]["_key"] == "default"
    assert initial.json()["data"]["filters"] == {}

    payload = {
        "filters": {
            "actors": {"visible": True, "order": 0, "defaultValue": "演员A"},
            "sortBy": {"visible": True, "order": 19, "defaultValue": "rating:-1"},
        }
    }
    update = client.put("/api/content/movies/filter-config", json=payload, headers=headers)
    assert update.status_code == HTTPStatus.OK
    assert update.json()["data"]["success"] is True

    loaded = client.get("/api/content/movies/filter-config", headers=headers)
    assert loaded.json()["data"]["filters"] == payload["filters"]
    assert not config_path.exists()


def test_movie_filter_options(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    seed_movie()
    session = TestingSessionLocal()
    session.add(Movie(
        code="BBB-002",
        source_url="https://javdb.com/v/bbb",
        source_name="第二部电影",
        release_date=date(2026, 2, 2),
        duration=90,
        rating=Decimal("3.5"),
        actors=["演员B"],
        tags=["标签B"],
        director="导演B",
        maker="片商B",
        series="系列B",
        source_task_ids=[TASK_ID_B],
    ))
    session.commit()
    session.close()

    actor_response = client.get("/api/content/movies/filters?type=actor", headers=headers)
    tag_response = client.get("/api/content/movies/filters?type=tag", headers=headers)
    director_response = client.get("/api/content/movies/filters?type=director", headers=headers)
    invalid_response = client.get("/api/content/movies/filters?type=bad", headers=headers)

    assert actor_response.json()["data"] == ["演员A", "演员B"]
    assert tag_response.json()["data"] == ["标签A", "标签B"]
    assert director_response.json()["data"] == ["导演B"]
    assert invalid_response.status_code == HTTPStatus.BAD_REQUEST


def test_movie_filter_options_prefer_movie_filters_cache(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    session.add(Movie(
        code="CACHE-001",
        source_url="https://javdb.com/v/cache001",
        source_name="缓存回退验证",
        actors=["电影演员"],
        tags=["电影标签"],
        director="电影导演",
        maker="电影片商",
        series="电影系列",
        source_task_ids=[TASK_ID_A],
    ))
    session.add(MovieFilter(type="actor", name="缓存演员", count=1))
    session.add(MovieFilter(type="tag", name="缓存标签", count=1))
    session.add(MovieFilter(type="director", name="缓存导演", count=1))
    session.add(MovieFilter(type="maker", name="缓存片商", count=1))
    session.add(MovieFilter(type="series", name="缓存系列", count=1))
    session.commit()
    session.close()

    actor_response = client.get("/api/content/movies/filters?type=actor", headers=headers)
    tag_response = client.get("/api/content/movies/filters?type=tag", headers=headers)
    director_response = client.get("/api/content/movies/filters?type=director", headers=headers)
    maker_response = client.get("/api/content/movies/filters?type=maker", headers=headers)
    series_response = client.get("/api/content/movies/filters?type=series", headers=headers)

    assert actor_response.status_code == HTTPStatus.OK
    assert actor_response.json()["data"] == ["缓存演员"]
    assert tag_response.json()["data"] == ["缓存标签"]
    assert director_response.json()["data"] == ["缓存导演"]
    assert maker_response.json()["data"] == ["缓存片商"]
    assert series_response.json()["data"] == ["缓存系列"]


def seed_filter_movies() -> None:
    session = TestingSessionLocal()
    session.add_all([
        Movie(
            code="AAA-100",
            source_url="https://javdb.com/v/aaa100",
            source_name="高分电影",
            release_date=date(2026, 1, 10),
            duration=120,
            rating=Decimal("4.8"),
            actors=["演员A", "演员C"],
            tags=["标签A"],
            director="导演A",
            maker="片商A",
            series="系列A",
            source_task_ids=[TASK_ID_A],
            storage_summary={"storage_status": "stored", "last_status": "stored"},
        ),
        Movie(
            code="BBB-200",
            source_url="https://javdb.com/v/bbb200",
            source_name="低分电影",
            release_date=date(2026, 2, 20),
            duration=90,
            rating=Decimal("2.2"),
            actors=["演员B"],
            tags=["标签B", "标签C"],
            director="导演B",
            maker="片商B",
            series="系列B",
            source_task_ids=[TASK_ID_B],
            storage_summary={"last_status": "missing"},
        ),
    ])
    session.commit()
    session.close()


def test_list_movies_supports_original_filter_contract(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    seed_filter_movies()

    response = client.get(
        "/api/content/movies",
        params={
            "search": "电影",
            "source_task_id": str(TASK_ID_A),
            "actors": "演员A",
            "actors_not": "演员B",
            "tags": "标签A",
            "director": "导演A",
            "maker": "片商A",
            "series": "系列A",
            "rating_min": 4,
            "rating_max": 5,
            "actors_count_min": 2,
            "actors_count_max": 2,
            "release_date_from": "2026-01-01",
            "release_date_to": "2026-01-31",
            "storage_status": "stored",
            "page": 1,
            "limit": 20,
            "sort_by": "rating",
            "sort_order": -1,
        },
        headers=headers,
    )

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["total"] == 1
    assert body["rows"][0]["code"] == "AAA-100"
    assert body["rows"][0]["_id"] == body["rows"][0]["id"]
    assert str(TASK_ID_A) in body["rows"][0]["source_task_ids"]


def test_list_movies_not_stored_filter(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    session.add(Movie(code="CCC-300", source_url="https://javdb.com/v/ccc300", source_name="无存储", source_task_ids=[TASK_ID_C], storage_summary={}))
    session.add(Movie(code="DDD-400", source_url="https://javdb.com/v/ddd400", source_name="已存储", source_task_ids=[TASK_ID_C], storage_summary={"storage_status": "stored", "last_status": "stored"}))
    session.commit()
    session.close()

    response = client.get("/api/content/movies?storage_status=not_stored", headers=headers)

    assert response.status_code == HTTPStatus.OK
    assert [row["code"] for row in response.json()["rows"]] == ["CCC-300"]


def test_sync_movie_storage_status_scans_target_folders_and_records_locations(db_session, admin_user):
    from dataclasses import dataclass

    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies.storage_status import sync_movie_storage_status
    from shared.database.models.content import Movie

    @dataclass
    class RemoteFile:
        name: str
        full_path: str
        size: int
        is_directory: bool = False

    class Provider:
        def __init__(self) -> None:
            self.list_calls: list[str] = []

        def list_files(self, path, force_refresh=False):
            self.list_calls.append(path)
            if path == "/Movies/A/ABC-001":
                return [
                    RemoteFile("ABC-001-C.mp4", "/Movies/A/ABC-001/ABC-001-C.mp4", 500 * 1024 * 1024),
                ]
            return []

    crawl_task = CrawlTask(name="source-A", storage_location="A", owner_id=admin_user.id)
    movie = Movie(
        code="abc-001",
        source_name="sync movie",
        source_task_ids=[],
        storage_summary={},
    )
    db_session.add_all([crawl_task, movie])
    db_session.flush()
    movie.source_task_ids = [crawl_task.id]
    db_session.commit()

    result = sync_movie_storage_status(
        db=db_session,
        movie=movie,
        provider=Provider(),
        config={
            "target_folder": "/Movies",
            "video_extensions": [".mp4", ".mkv"],
            "minimum_video_size_mb": 100,
        },
        source="manual_sync",
    )

    assert result.status == "stored"
    assert result.found_count == 1
    assert movie.storage_summary["storage_status"] == "stored"
    assert movie.storage_summary["last_status"] == "stored"
    assert movie.storage_summary["locations"] == [
        {
            "path": "/Movies/A/ABC-001/ABC-001-C.mp4",
            "target_folder": "/Movies/A/ABC-001",
            "storage_location": "A",
            "file_name": "ABC-001-C.mp4",
            "size": 500 * 1024 * 1024,
            "exists": True,
            "source": "manual_sync",
        }
    ]


def test_sync_movie_storage_status_discovers_manual_category_folder(db_session, admin_user):
    from dataclasses import dataclass

    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies.storage_status import sync_movie_storage_status
    from shared.database.models.content import Movie

    @dataclass
    class RemoteFile:
        name: str
        full_path: str
        size: int
        is_directory: bool = False

    class Provider:
        def __init__(self) -> None:
            self.list_calls: list[str] = []

        def list_files(self, path, force_refresh=False):
            self.list_calls.append(path)
            if path == "/嘿嘿/日本":
                return [
                    RemoteFile("巨乳|熟女|BBW", "/嘿嘿/日本/巨乳|熟女|BBW", 0, True),
                    RemoteFile("loose.txt", "/嘿嘿/日本/loose.txt", 1, False),
                ]
            if path == "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U":
                return [
                    RemoteFile(
                        "ALDN-206-U.mp4",
                        "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U/ALDN-206-U.mp4",
                        500 * 1024 * 1024,
                    ),
                ]
            return []

    provider = Provider()
    crawl_task = CrawlTask(name="source-A", storage_location="A", owner_id=admin_user.id)
    movie = Movie(
        code="ALDN-206",
        source_name="manual category sync movie",
        source_task_ids=[],
        storage_summary={},
    )
    db_session.add_all([crawl_task, movie])
    db_session.flush()
    movie.source_task_ids = [crawl_task.id]
    db_session.commit()

    result = sync_movie_storage_status(
        db=db_session,
        movie=movie,
        provider=provider,
        config={
            "target_folder": "/嘿嘿/日本",
            "video_extensions": [".mp4", ".mkv"],
            "minimum_video_size_mb": 100,
        },
        source="manual_sync",
    )

    assert result.status == "stored"
    assert result.found_count == 1
    assert "/嘿嘿/日本/A/ALDN-206" in result.checked_targets
    assert "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U" in result.checked_targets
    assert movie.storage_summary["storage_status"] == "stored"
    assert movie.storage_summary["locations"] == [
        {
            "path": "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U/ALDN-206-U.mp4",
            "target_folder": "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U",
            "storage_location": "巨乳|熟女|BBW",
            "file_name": "ALDN-206-U.mp4",
            "size": 500 * 1024 * 1024,
            "exists": True,
            "source": "manual_sync",
        }
    ]


def test_movie_payload_and_filter_use_three_storage_statuses(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    session.add_all([
        Movie(code="SYNC-100", source_url="https://example.test/1", source_name="默认未存储", storage_summary={}),
        Movie(code="SYNC-200", source_url="https://example.test/2", source_name="入库中", storage_summary={"storage_status": "storing"}),
        Movie(code="SYNC-300", source_url="https://example.test/3", source_name="已存储", storage_summary={"storage_status": "stored"}),
    ])
    session.commit()
    session.close()

    not_stored = client.get("/api/content/movies?storage_status=not_stored", headers=headers)
    storing = client.get("/api/content/movies?storage_status=storing", headers=headers)
    stored = client.get("/api/content/movies?storage_status=stored", headers=headers)

    assert [row["code"] for row in not_stored.json()["rows"]] == ["SYNC-100"]
    assert not_stored.json()["rows"][0]["storage_status"] == "not_stored"
    assert [row["code"] for row in storing.json()["rows"]] == ["SYNC-200"]
    assert storing.json()["rows"][0]["storage_status"] == "storing"
    assert [row["code"] for row in stored.json()["rows"]] == ["SYNC-300"]
    assert stored.json()["rows"][0]["storage_status"] == "stored"


def test_movie_list_filters_by_scraping_status_before_pagination(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    session.add_all([
        Movie(code="SCRAPE-100", source_url="https://example.test/scrape1", source_name="已刮削", scraping_status="scraped"),
        Movie(code="SCRAPE-200", source_url="https://example.test/scrape2", source_name="未刮削", scraping_status="not_scraped"),
        Movie(code="SCRAPE-300", source_url="https://example.test/scrape3", source_name="未检查", scraping_status=None),
    ])
    session.commit()
    session.close()

    scraped = client.get("/api/content/movies?scraping_status=scraped&limit=1", headers=headers)
    not_scraped = client.get("/api/content/movies?scraping_status=not_scraped&limit=1", headers=headers)
    combined = client.get("/api/content/movies?storage_status=not_stored&scraping_status=scraped", headers=headers)

    assert scraped.status_code == 200
    assert scraped.json()["total"] == 1
    assert [row["code"] for row in scraped.json()["rows"]] == ["SCRAPE-100"]
    assert not_scraped.status_code == 200
    assert not_scraped.json()["total"] == 1
    assert [row["code"] for row in not_scraped.json()["rows"]] == ["SCRAPE-200"]
    assert [row["code"] for row in combined.json()["rows"]] == ["SCRAPE-100"]


def test_storage_sync_selection_respects_scraping_status_filter(db_session) -> None:
    from backend.app.modules.content.movies.storage_sync_service import select_movies_for_storage_sync

    db_session.add_all([
        Movie(code="SYNC-SCRAPE-1", source_url="https://example.test/sync1", source_name="已刮削", scraping_status="scraped"),
        Movie(code="SYNC-SCRAPE-2", source_url="https://example.test/sync2", source_name="未刮削", scraping_status="not_scraped"),
    ])
    db_session.commit()

    rows = select_movies_for_storage_sync(
        db_session,
        movie_ids=None,
        filters={"scraping_status": "not_scraped"},
    )

    assert [movie.code for movie in rows] == ["SYNC-SCRAPE-2"]


def test_sync_movie_storage_status_api_syncs_selected_movies(client: TestClient, admin_user, monkeypatch, tmp_path):
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.storage.index.models import StorageIndexMetadata, StorageIndexRecord
    from backend.app.modules.storage.index.store import StorageIndexStore
    from shared.database.models.content import Movie
    from shared.runtime_config import RuntimeConfigPaths

    # Set up storage index with the movie's data
    paths = RuntimeConfigPaths(
        config_dir=tmp_path,
        database_file=tmp_path / "database.conf",
        redis_file=tmp_path / "redis.conf",
        storage_file=tmp_path / "storage.conf",
        storage_index_file=tmp_path / "storage_index.jsonl",
        storage_index_meta_file=tmp_path / "storage_index.meta.json",
    )
    store = StorageIndexStore(paths)
    store.begin_temp_index("/Movies")
    store.write_temp_tree(store.tree_from_records("/Movies", [StorageIndexRecord(
        code="SYNC-API-001",
        path="/Movies/A/SYNC-API-001/SYNC-API-001.mp4",
        target_folder="/Movies/A/SYNC-API-001",
        storage_location="A",
        file_name="SYNC-API-001.mp4",
        size=500 * 1024 * 1024,
        indexed_at="2026-07-09T00:00:00+00:00",
    )], indexed_at="2026-07-09T00:00:00+00:00"))
    store.finalize_temp_index(StorageIndexMetadata(
        target_folder="/Movies",
        status="completed",
        started_at="2026-07-09T00:00:00+00:00",
        completed_at="2026-07-09T00:01:00+00:00",
        video_count=1,
    ))
    monkeypatch.setattr(
        "backend.app.modules.content.movies.storage_sync_service.StorageIndexStore",
        lambda: store,
    )
    monkeypatch.setattr(
        "backend.app.modules.storage.tasks.events.publish_movie_storage_updated",
        lambda *args, **kwargs: None,
    )

    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    crawl_task = CrawlTask(name="source-A", storage_location="A", owner_id=admin_user.id)
    movie = Movie(code="SYNC-API-001", source_name="selected sync", source_task_ids=[], storage_summary={})
    session.add_all([crawl_task, movie])
    session.flush()
    movie.source_task_ids = [crawl_task.id]
    movie_id = str(movie.id)
    session.commit()
    session.close()

    response = client.post(
        "/api/content/movies/storage-sync",
        json={"movie_ids": [movie_id]},
        headers=headers,
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["total"] == 1
    assert payload["stored_count"] == 1
    assert payload["not_stored_count"] == 0
    assert payload["results"][0]["movie_id"] == movie_id
    assert payload["results"][0]["status"] == "stored"

    detail = client.get(f"/api/content/movies/{movie_id}", headers=headers).json()["data"]
    assert detail["storage_status"] == "stored"
    assert detail["storage_summary"]["locations"][0]["path"] == "/Movies/A/SYNC-API-001/SYNC-API-001.mp4"


def test_delete_movies_database_only_api_deletes_selected_movies(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    movie = Movie(code="DEL-DB-001", source_url="https://example.test/delete-db", source_name="delete db")
    session.add(movie)
    session.commit()
    movie_id = str(movie.id)
    session.close()

    response = client.post(
        "/api/content/movies/delete",
        json={"movie_ids": [movie_id], "mode": "database_only"},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.OK
    assert response.json()["data"]["deleted_movies"] == 1
    assert client.get(f"/api/content/movies/{movie_id}", headers=headers).status_code == HTTPStatus.NOT_FOUND


def test_delete_movies_cloud_only_api_deletes_cloud_folders_and_keeps_movie(client: TestClient, admin_user, monkeypatch, tmp_path) -> None:
    from shared.settings_store import SettingsStore
    # The API always checks the NAS mapping; do not rely on a developer's local scraping.conf.
    SettingsStore().write("scraping", {"scrape_root": str(tmp_path), "media_root": "/media"})
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    movie = Movie(
        code="DEL-CLOUD-001",
        source_url="https://example.test/delete-cloud",
        source_name="delete cloud",
        storage_summary={
            "storage_status": "stored",
            "last_status": "stored",
            "locations": [
                {
                    "path": "/Movies/A/DEL-CLOUD-001/DEL-CLOUD-001.mp4",
                    "target_folder": "/Movies/A/DEL-CLOUD-001",
                    "storage_location": "A",
                }
            ],
        },
    )
    session.add(movie)
    session.commit()
    movie_id = str(movie.id)
    session.close()

    deleted: list[str] = []

    class Factory:
        def create(self, config):
            return object()

    class Gateway:
        def __init__(self, client):
            return None

        def delete_file(self, path):
            deleted.append(path)

    from contextlib import contextmanager

    class ConfigService:
        def __init__(self):
            self.provider_factory = Factory()
            self.gateway_class = Gateway

        def get_raw_config(self):
            return {"target_folder": "/Movies"}

        @contextmanager
        def open_provider(self):
            config = self.get_raw_config()
            client = self.provider_factory.create(config)
            try:
                yield config, self.gateway_class(client)
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()

    monkeypatch.setattr(
        "backend.app.modules.storage.config.service.StorageConfigService",
        ConfigService,
    )

    response = client.post(
        "/api/content/movies/delete",
        json={"movie_ids": [movie_id], "mode": "cloud_only"},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.OK, response.text
    assert deleted == ["/Movies/A/DEL-CLOUD-001"]
    detail = client.get(f"/api/content/movies/{movie_id}", headers=headers).json()["data"]
    assert detail["storage_status"] == "not_stored"
    assert detail["storage_summary"]["locations"] == []


def test_storage_scan_ignores_small_non_video_and_provider_errors() -> None:
    from shared.database.models.content import Movie
    from backend.app.modules.content.movies.storage_scan import is_matching_video, scan_movie_storage_locations

    movie = Movie(code="ABC-001", source_name="Movie")
    assert is_matching_video(movie, {"name": "ABC-001.txt", "path": "/Movies/ABC-001.txt", "size": 999999999, "is_dir": False}, {"video_extensions": [".mp4"], "minimum_video_size_mb": 100}) is False
    assert is_matching_video(movie, {"name": "ABC-001.mp4", "path": "/Movies/ABC-001.mp4", "size": 1, "is_dir": False}, {"video_extensions": [".mp4"], "minimum_video_size_mb": 100}) is False

    class Provider:
        def list_files(self, path):
            raise RuntimeError("remote down")

    checked, found = scan_movie_storage_locations(
        movie,
        Provider(),
        {"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
        [{"target_folder": "/Movies/A/ABC-001", "storage_location": "A"}],
        "test",
    )
    assert checked == ["/Movies/A/ABC-001"]
    assert found == []


def test_movie_list_query_helpers_preserve_sort_and_storage_filter(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    seed_filter_movies()

    response = client.get(
        "/api/content/movies?storage_status=stored&sort_by=rating&sort_order=-1&page=1&limit=10",
        headers=headers,
    )

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["total"] == 1
    assert body["rows"][0]["code"] == "AAA-100"


def test_bulk_storage_sync_uses_index_without_remote_listing(db_session, admin_user, tmp_path, monkeypatch):
    from shared.runtime_config import RuntimeConfigPaths
    from backend.app.modules.storage.index.models import StorageIndexMetadata, StorageIndexRecord
    from backend.app.modules.storage.index.store import StorageIndexStore
    from backend.app.modules.content.movies.storage_sync_service import sync_movies_storage_statuses
    from shared.database.models.content import Movie

    paths = RuntimeConfigPaths(
        config_dir=tmp_path,
        database_file=tmp_path / "database.conf",
        redis_file=tmp_path / "redis.conf",
        storage_file=tmp_path / "storage.conf",
        storage_index_file=tmp_path / "storage_index.jsonl",
        storage_index_meta_file=tmp_path / "storage_index.meta.json",
    )
    store = StorageIndexStore(paths)
    store.begin_temp_index()
    store.append_temp_record(
        StorageIndexRecord(
            "ALDN-206",
            "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U/ALDN-206-U.mp4",
            "/嘿嘿/日本/巨乳|熟女|BBW/ALDN-206-U",
            "巨乳|熟女|BBW",
            "ALDN-206-U.mp4",
            500 * 1024 * 1024,
            "2026-07-09T00:00:00+00:00",
        )
    )
    store.finalize_temp_index(
        StorageIndexMetadata("/嘿嘿/日本", "completed", completed_at="2026-07-09T00:00:00+00:00", video_count=1)
    )
    monkeypatch.setattr("backend.app.modules.content.movies.storage_sync_service.StorageIndexStore", lambda: store)
    monkeypatch.setattr("backend.app.modules.storage.tasks.events.publish_movie_storage_updated", lambda *args, **kwargs: None)

    movie = Movie(code="ALDN-206", source_name="indexed movie", storage_summary={})
    db_session.add(movie)
    db_session.commit()

    payload = sync_movies_storage_statuses(db_session, user_id=str(admin_user.id), movies=[movie])

    assert payload.stored_count == 1
    assert movie.storage_summary["locations"][0]["path"].endswith("ALDN-206-U.mp4")


def test_create_magnet_refresh_run_accepts_single_and_batch_ids(client, db_session, auth_headers, test_user, monkeypatch) -> None:
    from backend.app.models.crawl_task import CrawlTask
    from shared.database.models.content import Movie

    source_task = CrawlTask(name="来源任务", storage_location="JP", owner_id=test_user.id)
    db_session.add(source_task)
    db_session.flush()
    movie_a = Movie(code="MAG-001", source_url="https://example.test/a", source_name="电影A", source_task_ids=[source_task.id])
    movie_b = Movie(code="MAG-002", source_url="https://example.test/b", source_name="电影B", source_task_ids=[source_task.id])
    db_session.add_all([movie_a, movie_b])
    db_session.commit()

    enqueued: list[str] = []
    monkeypatch.setattr("backend.app.modules.crawler.runtime.redis_state.CrawlerRuntimeState.enqueue_run", lambda self, run_id: enqueued.append(run_id))
    monkeypatch.setattr("backend.app.modules.crawler.runtime.worker.ensure_crawler_worker_started", lambda runtime: None)

    single = client.post("/api/content/movies/magnet-refresh", json={"movie_ids": [str(movie_a.id)]}, headers=auth_headers)
    batch = client.post("/api/content/movies/magnet-refresh", json={"movie_ids": [str(movie_a.id), str(movie_b.id)]}, headers=auth_headers)

    assert single.status_code == 201
    assert single.json()["data"]["crawl_mode"] == "magnet_refresh"
    assert batch.status_code == 201
    assert batch.json()["data"]["crawl_mode"] == "magnet_refresh"
    assert single.json()["data"]["task_id"] is None
    assert batch.json()["data"]["task_id"] is None
    assert db_session.query(CrawlTask).filter(CrawlTask.owner_id == test_user.id).count() == 1
    runs = client.get("/api/crawler/runs", headers=auth_headers)
    assert runs.status_code == 200
    run_ids = {row["id"] for row in runs.json()["rows"]}
    assert {single.json()["data"]["id"], batch.json()["data"]["id"]} <= run_ids
    from backend.app.modules.crawler.runs.router import _owned_run_query
    assert _owned_run_query(db_session, uuid.uuid4()).count() == 0
    assert len(enqueued) == 2


def test_magnet_refresh_creates_no_task_and_skips_missing_source_url(client, db_session, auth_headers, test_user, monkeypatch) -> None:
    from backend.app.models.crawl_run import CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from shared.database.models.content import Movie

    source_task = CrawlTask(name="来源任务", storage_location="JP", owner_id=test_user.id)
    db_session.add(source_task)
    db_session.flush()
    movie = Movie(code="MISS-001", source_url="", source_name="无URL", source_task_ids=[source_task.id])
    db_session.add(movie)
    db_session.commit()

    monkeypatch.setattr("backend.app.modules.crawler.runtime.redis_state.CrawlerRuntimeState.enqueue_run", lambda self, run_id: None)
    monkeypatch.setattr("backend.app.modules.crawler.runtime.worker.ensure_crawler_worker_started", lambda runtime: None)

    response = client.post("/api/content/movies/magnet-refresh", json={"movie_ids": [str(movie.id)]}, headers=auth_headers)

    assert response.status_code == 201
    run_id = uuid.UUID(response.json()["data"]["id"])
    assert response.json()["data"]["task_id"] is None
    assert db_session.query(CrawlTask).filter(CrawlTask.owner_id == test_user.id).count() == 1
    detail = db_session.query(CrawlRunDetailTask).filter(CrawlRunDetailTask.run_id == run_id).one()
    assert detail.code == "MISS-001"
    assert detail.status == "skipped"
    assert detail.error == "missing_source_url"


def test_execute_magnet_refresh_updates_only_magnets(db_session, test_user, monkeypatch) -> None:
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from backend.app.modules.content.movies.magnet_refresh import execute_magnet_refresh_run
    from shared.database.models.content import Movie, MovieMagnet

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(
        code="MAG-777",
        source_url="https://example.test/mag777",
        source_name="原始标题",
        actors=["演员A"],
        tags=["标签A"],
        source_task_ids=[task.id],
        raw_detail={"keep": True},
    )
    db_session.add(movie)
    db_session.flush()
    old_source_task_ids = list(movie.source_task_ids)
    run = CrawlRun(task_id=None, owner_id=test_user.id, task_name="磁力更新", status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    detail = CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    )
    db_session.add(detail)
    db_session.commit()

    class Provider:
        source = "javdb"

        def fetch_detail_with_magnets(self, request, **kwargs):
            return magnet_refresh.MovieDetailPayload(data={
                "code": "MAG-777",
                "source_name": "新标题不能覆盖",
                "actors": ["演员B"],
                "magnets": [
                    {
                        "magnet": "magnet:?xt=urn:btih:abcdef",
                        "name": "MAG-777",
                        "size_text": "1.2GB",
                        "file_text": "1 file",
                        "has_chinese_sub": True,
                    },
                    {
                        "magnet": "ed2k://|file|MAG-777-LTX.mp4|23310991360|0123456789abcdef0123456789abcdef|/",
                        "name": "MAG-777-LTX.mp4",
                        "size_text": "21.71GB",
                        "file_count": 1,
                        "tags": ["ED2K", "LTX破解"],
                    },
                ],
            })

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: Provider())

    result = execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    db_session.refresh(movie)
    magnets = db_session.query(MovieMagnet).filter(MovieMagnet.movie_id == movie.id).all()
    assert result["saved"] == 1
    assert any(m.magnet_url == "magnet:?xt=urn:btih:abcdef" for m in magnets)
    assert next(m for m in magnets if m.selected).magnet_url.startswith("ed2k://|file|")
    assert movie.source_name == "原始标题"
    assert movie.actors == ["演员A"]
    assert movie.tags == ["标签A"]
    assert movie.raw_detail == {"keep": True}
    assert [str(tid) for tid in movie.source_task_ids] == [str(tid) for tid in old_source_task_ids]


def test_execute_magnet_refresh_marks_no_magnets_skipped(db_session, test_user, monkeypatch) -> None:
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from backend.app.modules.content.movies.magnet_refresh import execute_magnet_refresh_run
    from shared.database.models.content import Movie

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(code="NOMAG-1", source_url="https://example.test/nomag", source_name="No Magnet", source_task_ids=[task.id])
    db_session.add(movie)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    detail = CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    )
    db_session.add(detail)
    db_session.commit()

    class Provider:
        source = "javdb"

        def fetch_detail_with_magnets(self, request, **kwargs):
            return magnet_refresh.MovieDetailPayload(data={"code": "NOMAG-1", "magnets": []})

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: Provider())

    result = execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    db_session.refresh(detail)
    assert result["skipped"] == 1
    assert detail.status == "skipped"
    assert detail.error == "no_magnets_found"


def test_magnet_refresh_uses_provider_registry_for_javdb(monkeypatch, db_session, test_user):
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from shared.database.models.content import Movie

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(
        code="ABC-001",
        source_url="https://javdb.com/v/abc",
        source_name="Example",
        actors=[],
        tags=[],
        source_task_ids=[task.id],
        source_task_url_ids=[],
    )
    db_session.add(movie)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    db_session.add(CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url=movie.source_url,
        task_final_url=movie.source_url,
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    ))
    db_session.commit()

    calls = []

    class FakeProvider:
        source = "javdb"

        def fetch_detail_with_magnets(self, request, **kwargs):
            calls.append(request)
            return magnet_refresh.MovieDetailPayload(data={
                "code": "ABC-001",
                "magnets": [{
                    "magnet": "magnet:?xt=urn:btih:abc",
                    "name": "ABC-001",
                    "size": 100,
                    "size_text": "100 MB",
                    "file_count": 1,
                    "file_text": "1 file",
                    "tags": [],
                    "has_chinese_sub": False,
                    "date": "2026-09-10",
                }],
            })

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: FakeProvider())

    result = magnet_refresh.execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    assert result["saved"] == 1
    assert calls[0].source == "javdb"
    assert calls[0].url == "https://javdb.com/v/abc"
    assert calls[0].name == "Example"
    assert calls[0].task_url == "https://javdb.com/v/abc"
    assert calls[0].task_final_url == "https://javdb.com/v/abc"


def test_magnet_refresh_normalizes_unknown_source_to_javdb() -> None:
    from backend.app.modules.content.movies import magnet_refresh

    assert magnet_refresh.normalize_magnet_source("javdb") == "javdb"
    assert magnet_refresh.normalize_magnet_source("javbus") == "javbus"
    assert magnet_refresh.normalize_magnet_source("unknown") == "javdb"
    assert magnet_refresh.normalize_magnet_source("") == "javdb"
    assert magnet_refresh.normalize_magnet_source(None) == "javdb"


def test_magnet_refresh_uses_javbus_provider_for_javbus_url(monkeypatch, db_session, test_user):
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from shared.database.models.content import Movie

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(code="BUS-001", source_url="https://www.javbus.com/BUS-001", source_name="Bus Movie", source_task_ids=[task.id])
    db_session.add(movie)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    db_session.add(CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url=movie.source_url,
        task_final_url=movie.source_url,
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    ))
    db_session.commit()

    seen_sources = []

    class Provider:
        def fetch_detail_with_magnets(self, request, **kwargs):
            seen_sources.append(request.source)
            return magnet_refresh.MovieDetailPayload(data={
                "code": "BUS-001",
                "magnets": [{"magnet": "magnet:?xt=urn:btih:bus", "name": "BUS-001"}],
            })

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: Provider())

    result = magnet_refresh.execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    assert result["saved"] == 1
    assert seen_sources == ["javbus"]


def test_magnet_refresh_falls_back_to_javdb_for_unknown_source(monkeypatch, db_session, test_user):
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from shared.database.models.content import Movie

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(code="UNK-001", source_url="https://example.test/UNK-001", source_name="Unknown Movie", source_task_ids=[task.id])
    db_session.add(movie)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    db_session.add(CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url=movie.source_url,
        task_final_url=movie.source_url,
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    ))
    db_session.commit()

    seen_sources = []

    class Provider:
        def fetch_detail_with_magnets(self, request, **kwargs):
            seen_sources.append(request.source)
            return magnet_refresh.MovieDetailPayload(data={
                "code": "UNK-001",
                "magnets": [{"magnet": "magnet:?xt=urn:btih:unknown", "name": "UNK-001"}],
            })

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: Provider())

    result = magnet_refresh.execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    assert result["saved"] == 1
    assert seen_sources == ["javdb"]


def test_magnet_refresh_marks_failed_provider_payload_as_crawl_failed(db_session, test_user, monkeypatch) -> None:
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from shared.database.models.content import Movie

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(code="CRAWL-001", source_url="https://javdb.com/v/crawl", source_name="Crawl Movie", source_task_ids=[task.id])
    db_session.add(movie)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    detail = CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url=movie.source_url,
        task_final_url=movie.source_url,
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    )
    db_session.add(detail)
    db_session.commit()

    class Provider:
        def fetch_detail_with_magnets(self, request, **kwargs):
            return magnet_refresh.MovieDetailPayload(status="failed", reason="blocked", data={})

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: Provider())

    result = magnet_refresh.execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    db_session.refresh(detail)
    assert result["failed"] == 1
    assert detail.status == "crawl_failed"
    assert detail.error == "blocked"


def test_magnet_refresh_marks_provider_failure(db_session, test_user, monkeypatch) -> None:
    from datetime import datetime
    from types import SimpleNamespace

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask
    from backend.app.modules.content.movies import magnet_refresh
    from shared.database.models.content import Movie

    task = CrawlTask(name="磁力更新", storage_location="", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    movie = Movie(code="FAIL-001", source_url="https://javdb.com/v/fail", source_name="Fail Movie", source_task_ids=[task.id])
    db_session.add(movie)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="magnet_refresh", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    detail = CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=movie.code,
        source_url=movie.source_url,
        source_name=movie.source_name,
        source_url_name="磁力更新",
        task_url=movie.source_url,
        task_final_url=movie.source_url,
        task_url_type="magnet_refresh",
        status="pending_crawl",
        item_data={"movie_id": str(movie.id)},
        created_at=datetime.now(),
    )
    db_session.add(detail)
    db_session.commit()

    class Provider:
        def fetch_detail_with_magnets(self, request, **kwargs):
            raise RuntimeError("provider exploded")

    monkeypatch.setattr(magnet_refresh, "build_magnet_provider", lambda source: Provider())

    result = magnet_refresh.execute_magnet_refresh_run(db_session, run, SimpleNamespace(is_stop_requested=lambda run_id: False))

    db_session.refresh(detail)
    assert result["failed"] == 1
    assert detail.status == "save_failed"
    assert detail.error == "provider exploded"
