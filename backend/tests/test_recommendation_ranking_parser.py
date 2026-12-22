from __future__ import annotations

import pytest
from scrapling.parser import Selector

from scraper.core.exceptions import AccessBlockedError
from scraper.spiders.javdb import javdb_parser, javdb_spider
from scraper.spiders.javdb.javdb_spider import JavdbSpider


def _card(
    *,
    href: str,
    code: str,
    title: str,
    score: str = "4.37分, 由893人評價",
    meta: str = "2026-12-19",
    tags: list[str] | None = None,
    rank: str | None = None,
) -> str:
    tag_html = "".join(f'<span class="tag">{tag}</span>' for tag in (tags or ["含中字磁鏈"]))
    if rank is not None:
        tag_html += f'<span class="tag is-dark">{rank}</span>'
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


def test_parse_ranking_recommendations_extracts_cards_and_rank() -> None:
    html = _page(
        [
            _card(
                href="/v/aaa111",
                code="AAA-001",
                title="排行第一",
                tags=["含中字磁鏈", "中文字幕"],
                rank="TOP 1",
            ),
            _card(href="/v/bbb222", code="BBB-002", title="排行第二"),
        ]
    )

    items = javdb_parser.parse_ranking_recommendations_page(
        Selector(html),
        source_page=1,
        start_position=0,
    )

    assert [item["code"] for item in items] == ["AAA-001", "BBB-002"]
    first, second = items
    assert first["source_url"] == "https://javdb.com/v/aaa111"
    assert first["source_key"] == "https://javdb.com/v/aaa111"
    assert first["title"] == "AAA-001 排行第一"
    assert first["cover"] == "https://c0.jdbstatic.com/covers/11/aaa111.jpg"
    assert first["rating"] == 4.37
    assert first["rating_count"] == 893
    assert first["release_date"] == "2026-12-19"
    assert first["tags"] == ["含中字磁链", "中文字幕"]
    assert first["labels"] == []
    assert first["position"] == 1
    assert first["page_number"] == 1
    assert second["position"] == 2

    page_two = javdb_parser.parse_ranking_recommendations_page(
        Selector(_page([_card(href="/v/ccc333", code="CCC-003", title="第二页")])),
        source_page=2,
        start_position=40,
    )
    assert page_two[0]["position"] == 41


class PageFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.urls: list[str] = []

    def get(self, url: str):
        self.urls.append(url)
        return Selector(self.pages[url])


def test_collect_top250_uses_native_pagination(monkeypatch) -> None:
    fetcher = PageFetcher(
        {
            "https://javdb.test/rankings/top": _page(
                [
                    _card(href="/v/aaa111", code="AAA-001", title="第一"),
                    _card(href="/v/bbb222", code="BBB-002", title="第二"),
                ]
            ),
            "https://javdb.test/rankings/top?page=2": _page(
                [_card(href="/v/ccc333", code="CCC-003", title="第二页")]
            ),
            "https://javdb.test/rankings/top?page=3": _page([]),
        }
    )
    spider = JavdbSpider(fetcher)
    monkeypatch.setattr(
        javdb_spider,
        "detect_access_state",
        lambda _page: type("State", (), {"ok": True})(),
    )

    result = spider.collect_ranking_recommendations(
        tab="top250",
        home_url="https://javdb.test",
        max_pages=5,
        page_delay_seconds=0,
    )

    assert fetcher.urls == [
        "https://javdb.test/rankings/top",
        "https://javdb.test/rankings/top?page=2",
        "https://javdb.test/rankings/top?page=3",
    ]
    assert result["pages_fetched"] == 3
    assert [item["code"] for item in result["items"]] == ["AAA-001", "BBB-002", "CCC-003"]
    assert [item["position"] for item in result["items"]] == [1, 2, 41]


def test_collect_playback_and_ranking_filters_build_native_urls(monkeypatch) -> None:
    monkeypatch.setattr(
        javdb_spider,
        "detect_access_state",
        lambda _page: type("State", (), {"ok": True})(),
    )
    playback_url = "https://javdb.test/rankings/playback?p=weekly&t=high_score"
    ranking_url = "https://javdb.test/rankings/movies?p=monthly&t=uncensored"
    card = _card(href="/v/aaa111", code="AAA-001", title="榜单")

    playback_fetcher = PageFetcher({playback_url: _page([card])})
    playback = JavdbSpider(playback_fetcher).collect_ranking_recommendations(
        tab="playback",
        period="weekly",
        home_url="https://javdb.test",
        page_delay_seconds=0,
    )
    assert playback_fetcher.urls == [playback_url]
    assert playback["items"][0]["position"] == 1

    ranking_fetcher = PageFetcher({ranking_url: _page([card])})
    ranking = JavdbSpider(ranking_fetcher).collect_ranking_recommendations(
        tab="ranking",
        period="monthly",
        category="uncensored",
        home_url="https://javdb.test",
        page_delay_seconds=0,
    )
    assert ranking_fetcher.urls == [ranking_url]
    assert ranking["items"][0]["source_url"] == "https://javdb.com/v/aaa111"


@pytest.mark.parametrize(
    ("html", "message"),
    [
        (
            "<html><head><title>登入 | JavDB</title></head>"
            "<body><form action='/login'><input type='password'></form></body></html>",
            "登录",
        ),
        (
            "<html><body><script>window.location.href='/plans';</script></body></html>",
            "权限",
        ),
        (
            "<html><head><title>會員方案 | JavDB</title></head>"
            "<body><section><h1>升級 VIP 會員</h1><p>開通會員解鎖完整榜單</p></section></body></html>",
            "权限",
        ),
    ],
)
def test_collect_ranking_reports_login_or_permission_pages(
    monkeypatch,
    html: str,
    message: str,
) -> None:
    monkeypatch.setattr(
        javdb_spider,
        "detect_access_state",
        lambda _page: type("State", (), {"ok": True})(),
    )
    fetcher = PageFetcher({"https://javdb.test/rankings/playback?p=daily&t=high_score": html})
    spider = JavdbSpider(fetcher)

    with pytest.raises(AccessBlockedError) as exc_info:
        spider.collect_ranking_recommendations(
            tab="playback",
            home_url="https://javdb.test",
            page_delay_seconds=0,
        )

    assert "JavDB 热播榜" in str(exc_info.value)
    assert message in str(exc_info.value)
