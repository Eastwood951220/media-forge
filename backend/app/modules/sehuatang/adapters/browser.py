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

        validate_target(base_url, base_url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context(service_workers="block")

                def guarded(route):
                    try:
                        request = route.request
                        response = fetch_browser_resource(
                            request.url,
                            request.method,
                            request.all_headers(),
                            request.post_data_buffer,
                            base_url,
                        )
                        # Set-Cookie headers may repeat; apply each without logging or flattening them.
                        from http.cookies import SimpleCookie
                        import time

                        for header in response.headers.get_list("set-cookie"):
                            parsed = SimpleCookie()
                            parsed.load(header)
                            for name, m in parsed.items():
                                host = urlsplit(base_url).hostname
                                domain = m["domain"] or host
                                if not (
                                    host == domain.lstrip(".")
                                    or host.endswith("." + domain.lstrip("."))
                                ):
                                    continue
                                cookie = {
                                    "name": name,
                                    "value": m.value,
                                    "domain": domain,
                                    "path": m["path"] or "/",
                                    "secure": bool(m["secure"]),
                                    "httpOnly": bool(m["httponly"]),
                                }
                                same_site = m["samesite"].capitalize()
                                if same_site in ("Lax", "Strict", "None"):
                                    cookie["sameSite"] = same_site
                                if m["expires"]:
                                    from email.utils import parsedate_to_datetime

                                    try:
                                        cookie["expires"] = parsedate_to_datetime(
                                            m["expires"]
                                        ).timestamp()
                                    except (ValueError, TypeError):
                                        continue
                                if m["max-age"]:
                                    try:
                                        cookie["expires"] = max(
                                            1, time.time() + int(m["max-age"])
                                        )
                                    except ValueError:
                                        continue
                                context.add_cookies([cookie])
                        headers = {
                            k: v
                            for k, v in response.headers.items()
                            if k.lower()
                            not in (
                                "set-cookie",
                                "content-length",
                                "content-encoding",
                                "transfer-encoding",
                            )
                        }
                        route.fulfill(
                            status=response.status_code,
                            headers=headers,
                            body=response.content,
                        )
                    except Exception:
                        route.abort()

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
                from .parsers import parse_user_id

                return SessionData(
                    cookies,
                    page.evaluate("navigator.userAgent"),
                    parse_user_id(page.content()),
                )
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


def fetch_browser_resource(url, method, headers, data, base_url, transport=None):
    """Intercept every browser request at a controlled, no-auto-redirect TLS exit."""
    import httpx
    from .http_client import PinnedTransport
    from urllib.parse import urljoin

    with httpx.Client(
        transport=transport or PinnedTransport(),
        follow_redirects=False,
        trust_env=False,
        timeout=15,
    ) as client:
        for _ in range(5):
            validate_target(url, base_url)
            response = client.request(method, url, headers=headers, content=data)
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            destination = urljoin(url, response.headers.get("location", ""))
            validate_target(destination, base_url)
            # Never replay a credential-bearing request, even on a same-site redirect.
            if method not in ("GET", "HEAD"):
                raise ValueError("拒绝登录请求重定向重放")
            url = destination
        raise ValueError("站点重定向次数过多")
