"""Normal browser login only; verification challenges are never bypassed."""

from urllib.parse import urlsplit
from .urls import validate_target, public_addresses
from .parsers import parse_login_state
from ..types import SessionData, OperationResult


def playwright_cookies(cookies):
    rows = []
    for c in cookies:
        row = {
            k: c[k]
            for k in ("name", "value", "domain", "path", "httpOnly", "secure")
            if k in c
        }
        row.setdefault("path", "/")
        row["sameSite"] = str(c.get("sameSite") or "Lax").capitalize()
        if row["sameSite"] not in ("Lax", "Strict", "None"):
            row["sameSite"] = "Lax"
        if c.get("expirationDate") is not None:
            row["expires"] = float(c["expirationDate"])
        rows.append(row)
    return rows


class BrowserSessionProvider:
    def login(self, auth, base_url):
        if auth.mode == "cookie":
            return SessionData(auth.cookies, "Mozilla/5.0 MediaForge-Sehuatang/1.0")
        if not auth.username or not auth.password:
            raise ValueError("缺少登录凭据")
        from playwright.sync_api import sync_playwright

        host = urlsplit(validate_target(base_url, base_url)).hostname
        ip = public_addresses(host)[0]
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True, args=[f"--host-resolver-rules=MAP {host} {ip}"]
            )
            try:
                context = browser.new_context()

                def guarded(route):
                    try:
                        validate_target(route.request.url, base_url)
                    except ValueError:
                        route.abort()
                        return
                    route.continue_()

                context.route("**/*", guarded)
                page = context.new_page()
                page.set_default_timeout(10000)
                page.goto(
                    base_url + "/index.php",
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                if (
                    page.locator(".enter-btn").count()
                    and page.locator(".enter-btn").is_visible()
                ):
                    page.locator(".enter-btn").click()
                    page.wait_for_load_state("domcontentloaded")
                page.goto(
                    base_url + "/member.php?mod=logging&action=login",
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                if parse_login_state(page.content()) == "blocked":
                    raise ValueError("需要人工验证")
                page.locator('input[name="username"]').first.fill(auth.username)
                page.locator('input[name="password"]').first.fill(auth.password)
                if auth.question_id:
                    page.locator('select[name="questionid"]').first.select_option(
                        str(auth.question_id)
                    )
                    page.locator('input[name="answer"]').first.fill(auth.answer or "")
                page.locator(
                    'button[name="loginsubmit"], input[name="loginsubmit"]'
                ).first.click()
                page.wait_for_timeout(1000)
                page.goto(
                    base_url + "/index.php",
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                if parse_login_state(page.content()) != "authenticated":
                    raise ValueError("登录未确认或需要人工验证")
                cookies = context.cookies()
                for c in cookies:
                    if c.get("expires", -1) > 0:
                        c["expirationDate"] = c["expires"]
                return SessionData(cookies, page.evaluate("navigator.userAgent"))
            finally:
                browser.close()

    def test_session(self, session, base_url):
        from .site import SehuatangSite

        return SehuatangSite(base_url).test_session(session)

    def execute(self, kind, session, base_url, topic=None, message=None):
        # No audited dynamic write path exists; fail closed rather than simulate success.
        return OperationResult(
            "needs_attention", "动态写入流程尚未完成站点验收，请人工处理"
        )
