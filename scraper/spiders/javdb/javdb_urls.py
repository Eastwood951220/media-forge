from urllib.parse import urlencode

from scraper.config.sites import JAVDB_SITE
from scraper.tasks.task_utils import build_page_url

BASE_URL = JAVDB_SITE["base_url"].rstrip("/")


def build_daily_page_url(page_no: int, base_url: str | None = None) -> str:
    root = (base_url or BASE_URL).rstrip("/")
    if page_no <= 1:
        return f"{root}/"
    return f"{root}/?page={page_no}"


def build_detail_url(path_or_url: str) -> str:
    if path_or_url.startswith("http"):
        return path_or_url

    if not path_or_url.startswith("/"):
        path_or_url = f"/{path_or_url}"

    return f"{BASE_URL}{path_or_url}"


def build_task_page_url(task_final_url: str, page: int) -> str:
    return build_page_url(task_final_url, page)


def build_ranking_page_url(
    tab: str,
    page_no: int = 1,
    *,
    period: str = "daily",
    category: str = "censored",
    year: int | None = None,
    base_url: str | None = None,
) -> str:
    """Build a native JavDB ranking page URL for one of the module tabs."""
    root = (base_url or BASE_URL).rstrip("/")
    safe_page = max(1, int(page_no))
    params: list[tuple[str, str]] = []

    if tab == "playback":
        path = "/rankings/playback"
        params.extend([("p", period or "daily"), ("t", "high_score")])
        if safe_page > 1:
            params.append(("page", str(safe_page)))
    elif tab == "top250":
        path = "/rankings/top"
        if year is not None:
            params.append(("t", f"y{int(year)}"))
        if safe_page > 1:
            params.append(("page", str(safe_page)))
    elif tab == "ranking":
        path = "/rankings/movies"
        params.extend([("p", period or "daily"), ("t", category or "censored")])
        if safe_page > 1:
            params.append(("page", str(safe_page)))
    else:
        raise ValueError(f"不支持的榜单类型: {tab}")

    query = urlencode(params)
    return f"{root}{path}{'?' + query if query else ''}"
