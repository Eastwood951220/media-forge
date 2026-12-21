"""Forum transport using the dedicated NAS Chrome profile over private CDP."""

from contextlib import contextmanager
import os
from urllib.parse import urljoin, urlsplit

import httpx
from playwright.sync_api import sync_playwright, Error as PlaywrightError

from ..types import SessionData
from .parsers import parse_login_state, parse_user_id
from .site import SehuatangSite
from .urls import validate_target


class ChromeAttention(ValueError):
    """Fixed, credential-free configuration or manual-intervention message."""


class DockerChromeSite(SehuatangSite):
    def browser_session(self, account):
        if os.getenv("SEHUATANG_CHROME_ACCOUNT_ID") != str(account.id):
            raise ChromeAttention("Docker Chrome 尚未绑定此账号")
        if not os.getenv("SEHUATANG_CHROME_CDP_URL"):
            raise ChromeAttention("尚未配置 Docker Chrome CDP 连接")
        if account.auth_mode != "browser":
            raise ChromeAttention("请将登录方式改为 Docker Chrome，并在浏览器中登录")
        session = SessionData([], "Docker Chrome")
        result = self.test_session(session)
        if result.state != "succeeded" or not session.user_id:
            raise ChromeAttention("请在 Docker Chrome 中登录或完成人工验证，再检测登录")
        return session

    @contextmanager
    def _page(self):
        endpoint = os.getenv("SEHUATANG_CHROME_CDP_URL", "")
        parsed = urlsplit(endpoint)
        if parsed.scheme not in ("http", "https", "ws", "wss") or not parsed.hostname:
            raise ChromeAttention("Docker Chrome CDP 地址未配置或无效")
        # Do not launch a substitute browser, export cookies or close remote Chrome.
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.connect_over_cdp(endpoint, timeout=10000)
                if not browser.contexts:
                    raise ChromeAttention("Docker Chrome 没有持久浏览器会话")
                context = browser.contexts[0]
                page = next(
                    (p for p in context.pages if self._is_site(p.url)), None
                )
                if page is None:
                    page = context.new_page()
                page.set_default_timeout(15000)
                yield page
        except PlaywrightError:
            raise ChromeAttention("Docker Chrome 连接或页面操作失败，请检查浏览器") from None

    def _is_site(self, url):
        try:
            validate_target(url, self.base_url)
            return True
        except (ValueError, TypeError):
            return False

    def test_session(self, session):
        # Require the actual account identity, not just an ambiguous balance page.
        from ..types import OperationResult

        response = self.request(session, "GET", "/index.php")
        state = parse_login_state(response.text)
        uid = parse_user_id(response.text)
        if state == "authenticated" and uid:
            session.user_id = uid
            return OperationResult("succeeded", "Docker Chrome 登录状态有效")
        return OperationResult("needs_attention", "请在 Docker Chrome 中登录或完成人工验证")

    def request(self, session, method, path, **kwargs):
        url = validate_target(urljoin(self.base_url + "/", path), self.base_url)
        with self._page() as page:
            if method == "GET":
                # Leave a visible verification page for the operator instead of
                # navigating away or attempting to solve it automatically.
                if self._is_site(page.url) and parse_login_state(page.content()) == "blocked":
                    raise ChromeAttention("Docker Chrome 页面需要人工验证")
                response = page.goto(url, wait_until="domcontentloaded", timeout=15000)
                validate_target(page.url, self.base_url)
                html = page.content()
                uid = parse_user_id(html)
                if session.user_id and uid and uid != session.user_id:
                    raise ChromeAttention("Docker Chrome 登录账号已变化，请重新检测")
                status = response.status if response else 200
                if status >= 400 and parse_login_state(html) != "blocked":
                    raise ChromeAttention("Docker Chrome 站点访问失败，请检查页面")
                return httpx.Response(status, text=html)
            if method != "POST":
                raise ValueError("不支持的站点请求方式")
            # Existing audited reply flow only; no challenge solving or redirect replay.
            # Send from the live same-origin page, so Chrome retains its own cookies.
            if not self.before_submit():
                raise ValueError("执行窗口结束或账号锁失效，未提交")
            validate_target(page.url, self.base_url)
            html = page.content()
            if (
                parse_login_state(html) != "authenticated"
                or not session.user_id
                or parse_user_id(html) != session.user_id
            ):
                raise ChromeAttention("Docker Chrome 登录状态已变化，未提交")
            if not self.before_submit():
                raise ValueError("执行窗口结束或账号锁失效，未提交")
            result = page.evaluate(
                """async ({url, data}) => {
                    if (new URL(url).origin !== location.origin) throw Error('origin');
                    const response = await fetch(url, {
                        method: 'POST', body: new URLSearchParams(data),
                        credentials: 'same-origin', redirect: 'manual',
                        signal: AbortSignal.timeout(15000)
                    });
                    return {status: response.status || 302, text: await response.text()};
                }""",
                {"url": url, "data": kwargs.get("data", {})},
            )
            return httpx.Response(result["status"], text=result["text"])
