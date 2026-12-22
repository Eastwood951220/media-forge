import pytest

from backend.app.modules.crawler.config.conf_reader import CrawlerRuntimeConfig
from scraper.core.security import AccessState
from scraper.spiders.javdb import javdb_spider as spider_module
from scraper.spiders.javdb.javdb_spider import JavdbSpider
from scraper.tasks.task_schema import CrawlTaskUrlEntry


class Fetcher:
    def get(self, url: str):
        return "<html></html>"


@pytest.fixture(autouse=True)
def isolated_runtime_config(monkeypatch):
    """These crawler unit tests must not connect to the configured application DB."""
    monkeypatch.setattr(
        spider_module,
        "read_crawler_runtime_config",
        lambda: CrawlerRuntimeConfig(),
    )


def test_incremental_list_phase_excludes_existing_codes_from_detail_tasks(monkeypatch) -> None:
    spider = JavdbSpider(fetcher=Fetcher())
    monkeypatch.setattr(
        spider_module,
        "read_crawler_runtime_config",
        lambda: CrawlerRuntimeConfig(MAX_LIST_PAGES=1),
    )
    monkeypatch.setattr(spider_module, "random_sleep", lambda *args, **kwargs: None)
    monkeypatch.setattr(spider_module, "detect_access_state", lambda page: AccessState(ok=True, status_code=None, reason="ok", message="ok"))
    monkeypatch.setattr(
        spider_module,
        "parse_search_page",
        lambda page, source_page: [
            {"code": "AAA-030", "url": "https://javdb.com/v/aaa030", "name": "AAA 030"},
            {"code": "AAA-031", "url": "https://javdb.com/v/aaa031", "name": "AAA 031"},
        ],
    )

    created_batches: list[list[dict]] = []
    already_exists: list[dict] = []
    result = spider.collect_detail_tasks_for_url(
        url_entry=CrawlTaskUrlEntry(url="https://javdb.com/actors/a", url_type="actors"),
        task_name="任务",
        crawl_mode="incremental",
        db_check_callback=lambda codes: {"AAA-030"},
        on_tasks_batch_created=created_batches.append,
        on_item_already_exists=already_exists.append,
    )

    assert [item["code"] for item in result] == ["AAA-031"]
    assert "status" not in result[0]
    assert [[item["code"] for item in batch] for batch in created_batches] == [["AAA-031"]]
    assert [item["code"] for item in already_exists] == ["AAA-030"]
    assert already_exists[0]["status"] == "skipped"
    assert already_exists[0]["reason"] == "already_exists"


def test_detail_phase_skips_existing_code_without_fetching(monkeypatch) -> None:
    spider = JavdbSpider(fetcher=Fetcher())
    monkeypatch.setattr(spider_module, "random_sleep", lambda *args, **kwargs: None)

    def fail_fetch(url: str):
        raise AssertionError("fetch should not be called for existing code")

    monkeypatch.setattr(spider, "fetch", fail_fetch)
    already_exists = []

    result = spider.run_detail_tasks(
        [{"code": "AAA-040", "url": "https://javdb.com/v/aaa040", "name": "AAA 040"}],
        task_name="任务",
        on_detail_check_callback=lambda code: code == "AAA-040",
        on_item_already_exists=already_exists.append,
    )

    assert result[0]["status"] == "skipped"
    assert result[0]["reason"] == "already_exists"
    assert already_exists[0]["code"] == "AAA-040"


def test_full_list_phase_keeps_existing_codes_as_skipped_tasks(monkeypatch) -> None:
    spider = JavdbSpider(fetcher=Fetcher())
    monkeypatch.setattr(
        spider_module,
        "read_crawler_runtime_config",
        lambda: CrawlerRuntimeConfig(MAX_LIST_PAGES=1),
    )
    monkeypatch.setattr(spider_module, "random_sleep", lambda *args, **kwargs: None)
    monkeypatch.setattr(spider_module, "detect_access_state", lambda page: AccessState(ok=True, status_code=None, reason="ok", message="ok"))
    monkeypatch.setattr(
        spider_module,
        "parse_search_page",
        lambda page, source_page: [
            {"code": "AAA-050", "url": "https://javdb.com/v/aaa050", "name": "AAA 050"},
            {"code": "AAA-051", "url": "https://javdb.com/v/aaa051", "name": "AAA 051"},
        ],
    )

    created_batches: list[list[dict]] = []
    already_exists: list[dict] = []
    result = spider.collect_detail_tasks_for_url(
        url_entry=CrawlTaskUrlEntry(url="https://javdb.com/actors/a", url_type="actors"),
        task_name="任务",
        crawl_mode="full",
        db_check_callback=lambda codes: {"AAA-050"},
        on_tasks_batch_created=created_batches.append,
        on_item_already_exists=already_exists.append,
    )

    assert [item["code"] for item in result] == ["AAA-050", "AAA-051"]
    assert result[0]["status"] == "skipped"
    assert result[0]["reason"] == "already_exists"
    assert [[item["code"] for item in batch] for batch in created_batches] == [["AAA-050", "AAA-051"]]
    assert already_exists == []


def test_incremental_threshold_stops_current_url_and_continues_next_url(monkeypatch) -> None:
    from scraper.tasks.task_schema import CrawlTask

    spider = JavdbSpider(fetcher=Fetcher())
    monkeypatch.setattr(
        spider_module,
        "read_crawler_runtime_config",
        lambda: CrawlerRuntimeConfig(MAX_LIST_PAGES=5),
    )
    monkeypatch.setattr(spider_module, "random_sleep", lambda *args, **kwargs: None)
    monkeypatch.setattr(spider_module, "detect_access_state", lambda page: AccessState(ok=True, status_code=None, reason="ok", message="ok"))

    fetched_urls: list[str] = []

    def fake_fetch(url: str):
        fetched_urls.append(url)
        return url

    monkeypatch.setattr(spider, "fetch", fake_fetch)

    def fake_parse(page: str, source_page: int):
        if "actors/a" in page:
            return [
                {"code": f"AAA-{i:03d}", "url": f"https://javdb.com/v/aaa{i:03d}", "name": f"AAA {i:03d}"}
                for i in range(40)
            ]
        return [
            {"code": "BBB-001", "url": "https://javdb.com/v/bbb001", "name": "BBB 001"},
        ]

    monkeypatch.setattr(spider_module, "parse_search_page", fake_parse)

    created_batches: list[list[dict]] = []
    task = CrawlTask(
        name="任务",
        urls=[
            CrawlTaskUrlEntry(url="https://javdb.com/actors/a", url_type="actors"),
            CrawlTaskUrlEntry(url="https://javdb.com/actors/b", url_type="actors"),
        ],
    )

    result = spider.collect_all_detail_tasks(
        task,
        crawl_mode="incremental",
        incremental_threshold=20,
        db_check_callback=lambda codes: {code for code in codes if code.startswith("AAA-")},
        on_tasks_batch_created=created_batches.append,
    )

    assert any("actors/a" in url and "page=1" in url for url in fetched_urls)
    assert not any("actors/a" in url and "page=2" in url for url in fetched_urls)
    assert any("actors/b" in url and "page=1" in url for url in fetched_urls)
    assert [item["code"] for item in result] == ["BBB-001"]
    assert [[item["code"] for item in batch] for batch in created_batches] == [["BBB-001"]]


def test_spider_reads_max_pages_from_conf_reader(monkeypatch) -> None:
    spider = JavdbSpider(fetcher=Fetcher())
    monkeypatch.setattr(
        spider_module,
        "read_crawler_runtime_config",
        lambda: CrawlerRuntimeConfig(MAX_LIST_PAGES=1),
    )
    monkeypatch.setattr(spider_module, "random_sleep", lambda *args, **kwargs: None)
    monkeypatch.setattr(spider_module, "detect_access_state", lambda page: AccessState(ok=True, status_code=None, reason="ok", message="ok"))
    monkeypatch.setattr(
        spider_module,
        "parse_search_page",
        lambda page, source_page: [
            {"code": f"AAA-{source_page}", "url": f"https://javdb.com/v/{source_page}", "name": f"AAA {source_page}"}
        ],
    )

    result = spider.collect_detail_tasks_for_url(
        url_entry=CrawlTaskUrlEntry(url="https://javdb.com/actors/a", url_type="actors"),
        task_name="任务",
    )

    assert [item["code"] for item in result] == ["AAA-1"]


def test_run_single_detail_task_processes_one_detail(monkeypatch) -> None:
    spider = JavdbSpider(fetcher=Fetcher())
    monkeypatch.setattr(spider_module, "random_sleep", lambda *args, **kwargs: None)
    monkeypatch.setattr(spider_module, "detect_access_state", lambda page: AccessState(ok=True, status_code=None, reason="ok", message="ok"))
    monkeypatch.setattr(spider, "fetch", lambda url: "<html>detail</html>")
    monkeypatch.setattr(
        spider_module,
        "parse_detail_page",
        lambda page: {"code": "AAA-060", "source_name": "AAA 060"},
    )
    completed: list[dict] = []

    result = spider.run_single_detail_task(
        {"code": "AAA-060", "url": "https://javdb.com/v/aaa060", "name": "AAA 060"},
        task_name="任务",
        on_detail_completed=completed.append,
    )

    assert result["status"] == "completed"
    assert result["detail"]["code"] == "AAA-060"
    assert completed[0]["code"] == "AAA-060"
