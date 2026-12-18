import re
from urllib.parse import urljoin, parse_qs, urlsplit
from bs4 import BeautifulSoup
from ..types import Topic
from .urls import validate_target


def parse_login_state(html: str):
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("script,style"):
        node.decompose()
    text = soup.get_text(" ", strip=True)
    if soup.select_one(
        '#challenge-form, .cf-turnstile, iframe[src*="challenges.cloudflare"], input[name="seccodeverify"]'
    ) or any(x in text for x in ("账号被锁", "访问受限", "人机验证", "验证码")):
        return "blocked"
    if soup.select_one('a[href*="action=logout"]'):
        return "authenticated"
    if soup.select_one('input[name="password"]'):
        return "anonymous"
    return "unknown"


def parse_signin_state(html: str):
    if parse_login_state(html) == "blocked":
        return "blocked"
    soup = BeautifulSoup(html, "html.parser")
    if any("今日已签到" in x.get_text() for x in soup.select(".ddpc_sign_btn_grey")):
        return "signed"
    if soup.select_one(".ddpc_sign_btn_red"):
        return "unsigned"
    return "unknown"


def parse_topics(html: str, fid: str, base_url: str) -> list[Topic]:
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for row in soup.select('tbody[id^="normalthread_"]'):
        if row.select_one('img[src*="lock"], .thread_locked'):
            continue
        link = row.select_one("a.xst")
        if not link:
            continue
        url = urljoin(base_url + "/", link.get("href", ""))
        try:
            validate_target(url, base_url)
        except ValueError:
            continue
        tid = parse_qs(urlsplit(url).query).get("tid", [""])[0]
        if not tid:
            m = re.search(r"/thread-(\d+)-", url)
            tid = m[1] if m else ""
        if tid.isdecimal() and int(tid) > 0:
            found[tid] = Topic(tid, fid, url, link.get_text(strip=True))
    return list(found.values())


def parse_user_id(html: str):
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.select("#um a[href]"):
        href = a.get("href", "")
        m = re.search(r"(?:[?&]uid=|space-uid-)(\d+)", href)
        if m:
            return m[1]
    return None


def has_daily_visit_credit(html: str, day) -> bool:
    """Only accept one credit-table row matching the requested Beijing date.

    Discuz labels this reward generically as 积分规则; this is evidence of the
    site's +1 rule, not proof that this particular request caused the reward.
    """
    from datetime import datetime

    soup = BeautifulSoup(html, "html.parser")
    for row in soup.select("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) != 4:
            continue
        operation, amount, _, timestamp = [c.get_text(" ", strip=True) for c in cells]
        if operation != "积分规则" or not re.fullmatch(r"金钱\s*\+\s*1", amount):
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})?", timestamp):
            continue
        try:
            if datetime.fromisoformat(timestamp).date() == day:
                return True
        except ValueError:
            continue
    return False
