import re
from typing import Any

from shared.common.download_links import ed2k_file_hash
from shared.common.magnet_variants import CODE_VARIANT_PATTERN, LTX_TAG, has_ltx_subtitle, is_ltx

from scraper.core.utils import clean_text, parse_size
from scraper.spiders.javdb.javdb_constants import (
    FIELD_MAPPING,
    FILTER_KEYWORD_FC2,
    TASK_STATUS_PENDING,
    TASK_STATUS_SKIPPED,
)
from scraper.spiders.javdb.actor_profile import parse_actor_metadata
from scraper.spiders.javdb.javdb_urls import build_detail_url


def _first_text(node, selectors: list[str]) -> str:
    for selector in selectors:
        value = node.css(selector).get()
        if value:
            return str(clean_text(value))
    return ""


def _all_text(node, selector: str) -> list[str]:
    values = node.css(selector).getall()
    return [str(clean_text(value)) for value in values if clean_text(value)]


def _all_attr(node, selector: str, attribute: str) -> list[str]:
    values = node.css(f"{selector}::attr({attribute})").getall()
    return [str(clean_text(value)) for value in values if clean_text(value)]


def _first_magnet_url(node, selectors: list[str]) -> str:
    ed2k_link = ""
    for selector in selectors:
        values = node.css(selector).getall()
        for value in values:
            candidate = str(clean_text(value))
            if candidate.lower().startswith("magnet:?"):
                return candidate
            if not ed2k_link and ed2k_file_hash(candidate):
                ed2k_link = candidate
    return ed2k_link


def _parse_field_value(field_name: str, row) -> Any:
    text = _first_text(row, ["span.value::text", "span::text"])
    link_texts = _all_text(row, "span.value a::text") or _all_text(row, "a::text")

    if field_name == "日期":
        return text

    if field_name == "時長":
        match = re.search(r"\d+", text)
        return int(match.group()) if match else 0

    if field_name in ("導演", "导演", "片商", "系列"):
        return link_texts[0] if link_texts else text

    if field_name in ("評分", "评分"):
        match = re.search(r"([\d.]+)", text)
        return float(match.group(1)) if match else 0.0

    if field_name in ("演員", "演员"):
        actor_female_links = _all_text(row, "span.value a.actor-female::text") or _all_text(row, "a.actor-female::text")
        if actor_female_links:
            return actor_female_links

        # Only include female actors (those followed by <strong class="symbol female">)
        female_actors = []
        value_node = row.css("span.value")
        if value_node:
            # Get all <a> and <strong> children in order
            children = value_node.css("a, strong.symbol")
            current_actor = None
            for child in children:
                class_name = child.css("::attr(class)").get("") or ""
                child_text = clean_text(child.css("::text").get() or "")
                if "symbol" not in class_name:
                    current_actor = child_text
                elif "female" in class_name and current_actor:
                    female_actors.append(current_actor)
                    current_actor = None
        if female_actors:
            return female_actors
        return []

    if field_name in ("類別", "类别"):
        return link_texts or ([text] if text else [])

    return text


def _parse_magnet_meta(meta_text: str) -> tuple[str, int | None, str]:
    parts = [str(clean_text(part)) for part in meta_text.split(",")]
    size_text = parts[0] if parts else ""
    file_text = parts[1] if len(parts) > 1 else ""
    file_count_match = re.search(r"\d+", file_text)
    file_count = int(file_count_match.group()) if file_count_match else None

    return size_text, file_count, file_text


# Keywords that indicate uncensored/pirated content
UNCENSORED_KEYWORDS = ("无码破解", "无码", "破解")

# Tags to filter out from tag name extraction
TAGS_FILTER_KEYWORDS = ("含磁鏈", "含磁链", "含字幕")

# Code suffixes: -C = Chinese subtitle, -U = uncensored, -UC = both
_SUFFIX_RE = re.compile(CODE_VARIANT_PATTERN, re.IGNORECASE)


def derive_magnet_tags(
    name: str, existing_tags: list[str]
) -> tuple[list[str], bool]:
    """Derive tags from magnet name keywords and code suffixes.

    Returns (enriched_tags, has_chinese_sub).
    """
    name = name or ""
    tags = list(existing_tags)
    has_chinese_sub = any("字幕" in t or "中字" in t for t in tags)

    if is_ltx(name, tags):
        if LTX_TAG not in tags:
            tags.append(LTX_TAG)
        if has_ltx_subtitle(name, tags) or any(word in name for word in ("字幕", "中字")):
            if "中文字幕" not in tags:
                tags.append("中文字幕")
            has_chinese_sub = True

    # Keyword-based: name contains uncensored keywords
    for keyword in UNCENSORED_KEYWORDS:
        if keyword in name:
            if "破解" not in tags:
                tags.append("破解")
            break

    # Suffix-based: parse code suffixes from the name
    for match in _SUFFIX_RE.finditer(name):
        suffix = match.group(1).upper()
        if suffix == "UC":
            if "中文字幕" not in tags:
                tags.append("中文字幕")
            has_chinese_sub = True
            if "破解" not in tags:
                tags.append("破解")
        elif suffix == "C":
            if "中文字幕" not in tags:
                tags.append("中文字幕")
            has_chinese_sub = True
        elif suffix == "U":
            if "破解" not in tags:
                tags.append("破解")

    return tags, has_chinese_sub


def is_fc2_task(name: str | None, url: str | None, code: str | None = None) -> bool:
    values = [
        name or "",
        url or "",
        code or "",
    ]
    joined = " ".join(values).lower()

    return FILTER_KEYWORD_FC2 in joined


def parse_search_page(
    page,
    source_page: int,
) -> list[dict]:
    tasks: list[dict] = []

    for node in page.css("div.item a.box"):
        name = _first_text(
            node,
            [
                "::attr(title)",
                ".video-title::text",
                ".video-title strong::text",
                "strong::text",
            ],
        )
        code = _first_text(node, [".video-title strong::text", "strong::text"])
        href = _first_text(node, ["::attr(href)", "a::attr(href)"])
        cover = _first_text(node, ["img::attr(src)", "img::attr(data-src)"])

        if not href:
            continue

        url = build_detail_url(href)
        task = {
            "url": url,
            "name": clean_text(name),
            "code": clean_text(code),
            "source_page": source_page,
            "status": TASK_STATUS_PENDING,
        }

        if cover:
            task["cover"] = cover

        if is_fc2_task(task.get("name"), task.get("url"), task.get("code")):
            task["status"] = TASK_STATUS_SKIPPED
            task["reason"] = "filtered_fc2"

        tasks.append(task)

    return tasks


DAILY_LABEL_MAP = {
    "今日新種": "today_new",
    "今日新种": "today_new",
    "今日首種": "today_first",
    "今日首种": "today_first",
    "昨日新種": "yesterday_new",
    "昨日新种": "yesterday_new",
    "昨日首種": "yesterday_first",
    "昨日首种": "yesterday_first",
}

_DAILY_TAG_TEXT_MAP = {
    "今日新種": "今日新种",
    "今日新种": "今日新种",
    "今日首種": "今日首种",
    "今日首种": "今日首种",
    "昨日新種": "昨日新种",
    "昨日新种": "昨日新种",
    "昨日首種": "昨日首种",
    "昨日首种": "昨日首种",
    "含中字磁鏈": "含中字磁链",
    "含中字磁链": "含中字磁链",
    "含磁鏈": "含磁链",
    "含磁链": "含磁链",
}


def _normalize_daily_tag_text(value: str) -> str:
    text = str(clean_text(value or ""))
    return _DAILY_TAG_TEXT_MAP.get(text, text)


_RANK_TEXT_RE = re.compile(r"^\s*(?:TOP\s*)?#?\s*(\d+)\s*$", re.IGNORECASE)


def _parse_movie_list_card(
    node,
    *,
    source_page: int,
    fallback_position: int,
) -> dict[str, Any] | None:
    anchor = node.css("a.box") or node.css("a[href]") or node
    href = _first_text(anchor, ["::attr(href)", "a::attr(href)"])
    if not href:
        return None

    raw_rank_text = _first_text(
        node,
        [".top250-rank-badge::text", ".rank::text", ".tag.is-dark::text"],
    )
    rank_match = _RANK_TEXT_RE.match(raw_rank_text)
    normalized_rank_text = str(clean_text(raw_rank_text or ""))

    raw_tags = _all_text(anchor, ".tags .tag::text") or _all_text(anchor, ".tag::text")
    labels: list[str] = []
    tags: list[str] = []
    for raw_tag in raw_tags:
        normalized_tag = _normalize_daily_tag_text(raw_tag)
        if normalized_rank_text and str(clean_text(raw_tag)) == normalized_rank_text:
            continue
        if normalized_tag and normalized_tag not in tags:
            tags.append(normalized_tag)
        label = DAILY_LABEL_MAP.get(raw_tag) or DAILY_LABEL_MAP.get(normalized_tag)
        if label and label not in labels:
            labels.append(label)

    code = _first_text(anchor, [".video-title strong::text", "strong::text"])
    title = _first_text(anchor, ["::attr(title)"])
    if not title:
        title = _first_text(
            anchor,
            [".video-title::text", ".video-title strong::text", "strong::text"],
        )
    if code and title and code not in title:
        title = f"{code} {title}"

    cover = _first_text(
        anchor,
        ["img::attr(src)", "img::attr(data-src)", "img::attr(data-original)"],
    )
    score_text = _first_text(anchor, [".score .value::text", ".score::text"])
    rating_match = re.search(r"([\d.]+)\s*分", score_text) or re.search(r"([\d.]+)", score_text)
    rating = 0.0
    if rating_match:
        try:
            rating = float(rating_match.group(1))
        except ValueError:
            rating = 0.0
    rating_count_match = re.search(r"(\d+)\s*人", score_text)
    rating_count = int(rating_count_match.group(1)) if rating_count_match else 0
    meta_text = " ".join(
        [*_all_text(anchor, ".meta::text"), *_all_text(anchor, ".time::text")]
    )
    release_match = re.search(r"\d{4}-\d{2}-\d{2}", meta_text)

    source_url = build_detail_url(href)
    position = int(rank_match.group(1)) if rank_match else max(0, fallback_position)
    return {
        "source_key": source_url,
        "source_url": source_url,
        "code": code,
        "title": title,
        "cover": cover,
        "rating": rating,
        "rating_count": rating_count,
        "release_date": release_match.group(0) if release_match else "",
        "tags": tags,
        "labels": labels,
        "page_number": source_page,
        "position": position,
    }


def parse_daily_recommendations_page(page, source_page: int) -> list[dict]:
    """Parse JavDB homepage cards carrying one of the four daily labels."""
    items: list[dict] = []

    for node in page.css("div.movie-list div.item") or page.css("div.item"):
        parsed = _parse_movie_list_card(
            node,
            source_page=source_page,
            fallback_position=0,
        )
        if parsed is None or not parsed["labels"]:
            continue
        parsed["position"] = 0
        items.append(parsed)

    return items


def parse_ranking_recommendations_page(
    page,
    source_page: int,
    start_position: int = 0,
) -> list[dict]:
    """Parse the native JavDB ranking cards shared by playback/top/ranking pages."""
    items: list[dict] = []
    for index, node in enumerate(
        page.css("div.movie-list div.item") or page.css("div.item")
    ):
        parsed = _parse_movie_list_card(
            node,
            source_page=source_page,
            fallback_position=start_position + index + 1,
        )
        if parsed is None:
            continue
        parsed["labels"] = []
        items.append(parsed)
    return items


def is_ranking_access_denied(page) -> bool:
    """Detect JavDB login/plan gates returned as page content or redirect scripts."""
    html = str(getattr(page, "html_content", "") or "")
    if re.search(r"window\.location\.href\s*=\s*['\"]/(?:login|plans)\b", html, re.IGNORECASE):
        return True

    page_url = str(getattr(page, "url", "") or "")
    if page_url and not re.search(r"/rankings/(?:playback|top|movies)\b", page_url):
        if re.search(r"/(?:login|plans)\b", page_url):
            return True

    try:
        title = " ".join(page.css("title::text").getall())
        has_movies = bool(page.css(".movie-list .item") or page.css("a[href^='/v/']"))
        if not has_movies and any(key in title for key in ("登入", "登录", "Login")):
            return True
        if not has_movies and page.css("input[type='password']"):
            return True
        if (
            not has_movies
            and not page.css(".movie-list")
            and not page.css(".empty-message")
        ):
            haystack = f"{title} {html}".lower()
            if any(
                keyword in haystack
                for keyword in (
                    "vip",
                    "會員",
                    "会员",
                    "訂閱",
                    "订阅",
                    "升級",
                    "升级",
                    "/plans",
                    "/login",
                )
            ):
                return True
    except Exception:
        return False
    return False


def _parse_detail_title_metadata(page) -> tuple[str, str]:
    heading = page.css(".video-detail h2.title.is-4")
    if not heading:
        return "", ""

    strong_texts = _all_text(heading[0], "strong::text")
    code = strong_texts[0] if strong_texts else ""
    current_title = _first_text(heading[0], ["strong.current-title::text"])
    title = current_title or (strong_texts[1] if len(strong_texts) > 1 else "")
    return code, title


def parse_detail_page(page) -> dict:
    code, structured_title = _parse_detail_title_metadata(page)
    title = structured_title or _first_text(page, ["h2.title::text", ".title::text", "title::text"])
    cover = _first_text(
        page,
        [
            ".video-cover img::attr(src)",
            ".movie-panel .cover img::attr(src)",
            "img.video-cover::attr(src)",
        ],
    )
    preview_images = _all_attr(page, ".preview-images a", "href")

    detail: dict[str, Any] = {
        "source_name": title,
        "cover": cover,
        "preview_images": preview_images,
        "release_date": "",
        "duration": 0,
        "director": "",
        "maker": "",
        "series": "",
        "rating": 0.0,
        "tags": [],
        "actors": [],
    }
    if code:
        detail["code"] = code

    for row in page.css("nav.movie-panel-info > div.panel-block, .movie-panel-info .panel-block"):
        label = _first_text(row, ["strong::text"]).rstrip(":").strip()
        key = FIELD_MAPPING.get(label)
        if not key:
            continue
        detail[key] = _parse_field_value(label, row)

    magnets = parse_magnets(page)
    if magnets:
        detail["magnets"] = magnets

    return detail


# 不同 url_type 对应的 section name 提取配置
_SECTION_NAME_CONFIG: dict[str, dict[str, str | bool]] = {
    "actors": {"selector": ".actor-section-name::text", "split_comma": True},
    "lists": {"selector": ".actor-section-name::text", "split_comma": False},
    "series": {"selector": ".section-title .section-name::text", "split_comma": False},
    "makers": {"selector": ".section-title .section-name::text", "split_comma": False},
    "directors": {"selector": ".section-title .section-name::text", "split_comma": False},
    "video_codes": {"selector": ".section-title .section-name::text", "split_comma": False},
}

def parse_actor_section_metadata(page) -> dict[str, list[str]]:
    metadata = parse_actor_metadata(page)
    return {
        "primary_names": metadata.primary_names,
        "aliases": metadata.aliases,
    }


def _extract_tags_name(page) -> str:
    """从页面提取标签名称。

    优先从 .section-title .section-name 提取（列表页），
    回退到 #tags 区域的 div.tag.is-info 提取（详情页）。
    """
    # Try listing page structure first: .section-title .section-name
    raw = _first_text(page, [".section-title .section-name::text"])
    if raw:
        return raw

    # Fall back to detail page structure: #tags div.tag.is-info
    tags_div = page.css("#tags")
    if not tags_div:
        return ""

    tag_elements = tags_div[0].css("div.tag.is-info")
    if not tag_elements:
        return ""

    tag_names = []
    for elem in tag_elements:
        text = clean_text(elem.css("::text").get() or "")
        if not text:
            continue

        if any(keyword in text for keyword in TAGS_FILTER_KEYWORDS):
            continue

        tag_names.append(text)

    if not tag_names:
        return ""

    return "-".join(tag_names)


def parse_page_section_name(page, url_type: str) -> str:
    """从页面的 section-title 区域提取名称。

    actors 类型: 取 actor-section-name，逗号分割取第一个
    lists 类型: 取 actor-section-name，完整返回
    series/makers/directors/video_codes 类型: 取 section-name
    search 类型: 返回空字符串
    tags 类型: 从 #tags 区域的 div.tag.is-info 提取
    """
    if url_type == "tags":
        return _extract_tags_name(page)

    config = _SECTION_NAME_CONFIG.get(url_type)
    if not config:
        return ""

    raw = _first_text(page, [config["selector"]])
    if not raw:
        return ""

    if config.get("split_comma"):
        return raw.split(",")[0].strip()

    return raw


def parse_magnets(page) -> list[dict]:
    magnets: list[dict] = []

    for node in page.css("#magnets-content .item"):
        magnet_url = _first_magnet_url(
            node,
            [
                ".magnet-name a::attr(href)",
                "a::attr(href)",
                "button.copy-to-clipboard::attr(data-clipboard-text)",
                "[data-clipboard-text]::attr(data-clipboard-text)",
            ],
        )

        name = _first_text(node, [".magnet-name .name::text", ".name::text", ".magnet-name a::text"])
        meta_text = _first_text(node, [".magnet-name .meta::text", ".meta::text"])
        if not (magnet_url or name or meta_text):
            continue

        size_text, file_count, file_text = _parse_magnet_meta(meta_text)
        html_tags = _all_text(node, ".magnet-name .tags .tag::text") or _all_text(node, ".tag::text")
        tags, has_chinese_sub = derive_magnet_tags(name, html_tags)
        date = _first_text(node, [".date .time::text", ".time::text"])

        magnets.append(
            {
                "magnet": magnet_url,
                "name": name,
                "size": round(parse_size(size_text), 2),
                "size_text": size_text,
                "file_count": file_count,
                "file_text": file_text,
                "tags": tags,
                "has_chinese_sub": has_chinese_sub,
                "date": date,
            }
        )

    return magnets
