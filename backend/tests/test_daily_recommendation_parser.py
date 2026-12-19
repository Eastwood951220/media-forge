from __future__ import annotations

from scrapling.parser import Selector

from scraper.spiders.javdb import javdb_spider
from scraper.spiders.javdb.javdb_parser import parse_daily_recommendations_page
from scraper.spiders.javdb.javdb_spider import JavdbSpider


def _card(*, href: str, code: str, title: str, score: str, meta: str, tags: list[str]) -> str:
    tag_html = "".join(f'<span class="tag">{tag}</span>' for tag in tags)
    return f"""
    <div class="item">
      <a href="{href}" class="box" title="{code} {title}">
        <div class="cover"><img src="https://c0.jdbstatic.com/covers/{href[-2:]}/{href.split('/')[-1]}.jpg"></div>
        <div class="video-title"><strong>{code}</strong> {title}</div>
        <div class="score"><span class="value">{score}</span></div>
        <div class="meta">{meta}</div>
        <div class="tags has-addons">{tag_html}</div>
      </a>
    </div>
    """


def _page(cards: list[str]) -> str:
    return f"<html><body><div class='movie-list'>{''.join(cards)}</div></body></html>"


TODAY_CARD = _card(
    href="/v/aaa111",
    code="AAA-001",
    title="今日新作",
    score="4.37分, 由893人評價",
    meta="2026-12-19",
    tags=["含中字磁鏈", "今日新種"],
)
YESTERDAY_CARD = _card(
    href="/v/bbb222",
    code="BBB-002",
    title="昨日首作",
    score="4.0分, 由17人評價",
    meta="2026-12-18",
    tags=["含磁鏈", "昨日首種"],
)
UNLABELLED_CARD = _card(
    href="/v/ccc333",
    code="CCC-003",
    title="无推荐标签",
    score="3.67分, 由20人評價",
    meta="2026-12-17",
    tags=["含磁鏈"],
)


def test_parse_daily_recommendations_only_keeps_four_label_cards() -> None:
    items = parse_daily_recommendations_page(
        Selector(_page([TODAY_CARD, YESTERDAY_CARD, UNLABELLED_CARD])),
        source_page=1,
    )

    assert len(items) == 2
    first, second = items
    assert first["source_url"] == "https://javdb.com/v/aaa111"
    assert first["source_key"] == "https://javdb.com/v/aaa111"
    assert first["code"] == "AAA-001"
    assert first["title"] == "AAA-001 今日新作"
    assert first["cover"] == "https://c0.jdbstatic.com/covers/11/aaa111.jpg"
    assert first["rating"] == 4.37
    assert first["rating_count"] == 893
    assert first["release_date"] == "2026-12-19"
    assert first["tags"] == ["含中字磁链", "今日新种"]
    assert first["labels"] == ["today_new"]
    assert first["page_number"] == 1

    assert second["code"] == "BBB-002"
    assert second["tags"] == ["含磁链", "昨日首种"]
    assert second["labels"] == ["yesterday_first"]


class PageFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.urls: list[str] = []

    def get(self, url: str):
        self.urls.append(url)
        return Selector(self.pages[url])


def test_collect_daily_recommendations_stops_at_first_page_without_labels(monkeypatch) -> None:
    fetcher = PageFetcher(
        {
            "https://javdb.test/": _page([TODAY_CARD, YESTERDAY_CARD]),
            "https://javdb.test/?page=2": _page([UNLABELLED_CARD]),
            "https://javdb.test/?page=3": _page([TODAY_CARD]),
        }
    )
    spider = JavdbSpider(fetcher)
    monkeypatch.setattr(javdb_spider, "detect_access_state", lambda _page: type("State", (), {"ok": True})())

    result = spider.collect_daily_recommendations(
        home_url="https://javdb.test",
        max_pages=5,
        page_delay_seconds=0,
    )

    assert fetcher.urls == ["https://javdb.test/", "https://javdb.test/?page=2"]
    assert result["pages_fetched"] == 2
    assert [item["code"] for item in result["items"]] == ["AAA-001", "BBB-002"]
    assert [item["position"] for item in result["items"]] == [1, 2]
