from scrapling.parser import Adaptor

from scraper.spiders.javdb.javdb_parser import parse_detail_page


def page(html: str) -> Adaptor:
    return Adaptor(html)


def test_parse_detail_page_extracts_code_and_current_title_from_video_detail_heading() -> None:
    parsed = parse_detail_page(
        page(
            """
            <html>
              <body>
                <div class="video-detail">
                  <h2 class="title is-4">
                    <strong>TIMD-036 </strong>
                    <strong class="current-title">極上メス男子ゆうきくん無限アクメ肉棒大乱交！！ </strong>
                  </h2>
                </div>
                <nav class="movie-panel-info">
                  <div class="panel-block"><strong>日期:</strong><span class="value">2026-07-10</span></div>
                </nav>
              </body>
            </html>
            """
        )
    )

    assert parsed["code"] == "TIMD-036"
    assert parsed["source_name"] == "極上メス男子ゆうきくん無限アクメ肉棒大乱交！！"
    assert parsed["release_date"] == "2026-07-10"


def test_parse_detail_page_uses_second_strong_when_current_title_class_is_missing() -> None:
    parsed = parse_detail_page(
        page(
            """
            <html>
              <body>
                <div class="video-detail">
                  <h2 class="title is-4">
                    <strong>ABC-123</strong>
                    <strong>Second Title</strong>
                  </h2>
                </div>
              </body>
            </html>
            """
        )
    )

    assert parsed["code"] == "ABC-123"
    assert parsed["source_name"] == "Second Title"


def test_parse_detail_page_keeps_existing_title_fallback_when_structured_heading_is_missing() -> None:
    parsed = parse_detail_page(
        page(
            """
            <html>
              <body>
                <h2 class="title">Fallback Title</h2>
              </body>
            </html>
            """
        )
    )

    assert "code" not in parsed
    assert parsed["source_name"] == "Fallback Title"


def test_parse_detail_page_returns_empty_actors_when_actor_row_has_only_male_symbols() -> None:
    parsed = parse_detail_page(
        page(
            """
            <html>
              <body>
                <nav class="movie-panel-info">
                  <div class="panel-block">
                    <strong>演員:</strong>
                    &nbsp;<span class="value">
                      <a href="/actors/Wr0g">タイ</a><strong class="symbol male">♂</strong>&nbsp;
                      <a href="/actors/274p">左慈半造</a><strong class="symbol male">♂</strong>&nbsp;
                      <a href="/actors/1BePW">渋谷優太</a><strong class="symbol male">♂</strong>&nbsp;
                    </span>
                  </div>
                </nav>
              </body>
            </html>
            """
        )
    )

    assert parsed["actors"] == []


def test_parse_detail_page_keeps_only_actors_followed_by_female_symbols() -> None:
    parsed = parse_detail_page(
        page(
            """
            <html>
              <body>
                <nav class="movie-panel-info">
                  <div class="panel-block">
                    <strong>演員:</strong>
                    &nbsp;<span class="value">
                      <a href="/actors/male">男優</a><strong class="symbol male">♂</strong>&nbsp;
                      <a href="/actors/female-a">女優A</a><strong class="symbol female">♀</strong>&nbsp;
                      <a href="/actors/female-b">女優B</a><strong class="symbol female">♀</strong>&nbsp;
                    </span>
                  </div>
                </nav>
              </body>
            </html>
            """
        )
    )

    assert parsed["actors"] == ["女優A", "女優B"]


def test_parse_detail_page_keeps_only_actor_female_links() -> None:
    parsed = parse_detail_page(
        page(
            """
            <html>
              <body>
                <nav class="movie-panel-info">
                  <div class="panel-block">
                    <strong>演員:</strong>
                    &nbsp;<span class="value">
                      <a class="actor-male" href="/actors/male">男優</a>,
                      <a class="actor-female" href="/actors/EZJ2">優梨まいな</a>,
                      <a class="actor-female" href="/actors/aKbg">宇野ゆかり</a>,
                      <a class="actor-female" href="/actors/YngAK">花城れん</a>
                    </span>
                  </div>
                </nav>
              </body>
            </html>
            """
        )
    )

    assert parsed["actors"] == ["優梨まいな", "宇野ゆかり", "花城れん"]


def test_ltx_magnet_names_and_tags_are_recognized():
    from scraper.spiders.javdb.javdb_parser import derive_magnet_tags

    for name in ("ABC-123.LTX模型破解.torrent", "+++ [ltx] ABC-123"):
        tags, sub = derive_magnet_tags(name, [])
        assert "LTX破解" in tags
        assert not sub
    for name, tags in (("ABC-123-LTXC.mp4", []), ("ABC-123-UC.LTX.torrent", []),
                       ("[LTX] ABC-123", ["字幕"])):
        actual, sub = derive_magnet_tags(name, tags)
        assert "LTX破解" in actual
        assert sub
    assert "LTX破解" in derive_magnet_tags("ABC-123", ["LTX破解"])[0]
    assert "LTX破解" not in derive_magnet_tags("ABC-123-C.torrent", [])[0]


def test_detail_category_does_not_mark_ordinary_magnets_as_ltx():
    parsed = parse_detail_page(page("""
      <div class="video-detail"><h2 class="title"><strong>ABC-123</strong><strong class="current-title">Example</strong></h2></div>
      <nav class="movie-panel-info"><div class="panel-block">
        <strong>类别:</strong><span class="value"><a href="/tags?c7=390">LTX破解</a></span>
      </div></nav>
      <div id="magnets-content">
        <div class="item"><div class="magnet-name"><a href="magnet:?xt=urn:btih:1"><span class="name">ABC-123-C.torrent</span></a></div></div>
        <div class="item"><div class="magnet-name"><a href="magnet:?xt=urn:btih:2"><span class="name">[LTX] ABC-123</span></a></div></div>
      </div>
    """))
    assert parsed["tags"] == ["LTX破解"]
    assert "LTX破解" not in parsed["magnets"][0]["tags"]
    assert "LTX破解" in parsed["magnets"][1]["tags"]


def test_code_subtitle_suffix_before_ltx_marker_without_subtitle_tag():
    from scraper.spiders.javdb.javdb_parser import derive_magnet_tags

    for name in (
        "SDDE-777-UC.LTX模型破解.torrent", "SDDE-777-C.LTX模型破解.torrent",
        "SDDE-777-c [LTX]", "[LTX] SDDE-777-uc", "SDDE-777-UC.torrent",
        "SDDE-777-C",
    ):
        tags, has_sub = derive_magnet_tags(name, ["高清"])
        assert has_sub, name
        assert "中文字幕" in tags
    for name in ("SDDE-777-U.LTX.torrent", "SDDE-777-CD1.LTX.torrent"):
        assert not derive_magnet_tags(name, ["高清"])[1]


def test_parse_ed2k_ltx_link_from_copy_button():
    from scraper.spiders.javdb.javdb_parser import parse_magnets

    link = "ed2k://|file|NITR-040-LTX.mp4|23310991360|0123456789abcdef0123456789abcdef|/"
    rows = parse_magnets(page(f"""
      <div id="magnets-content">
        <div class="item">
          <div class="magnet-name">
            <span class="name">NITR-040 4K .mp4 LTX</span>
            <span class="tag">ED2K</span><span class="tag">高清</span>
            <span class="meta">21.71GB, 1個文件</span>
          </div>
          <button class="copy-to-clipboard" data-clipboard-text="{link}">複製</button>
          <div class="date"><span class="time">2026-12-19</span></div>
        </div>
      </div>
    """))
    assert rows[0]["magnet"] == link
    assert rows[0]["tags"] == ["ED2K", "高清", "LTX破解"]
    assert rows[0]["file_count"] == 1
