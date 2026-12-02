import pytest
from backend.app.modules.sehuatang.adapters.browser import (
    BrowserSessionProvider,
    playwright_cookies,
)
from backend.app.modules.sehuatang.types import AccountAuth


def test_cookie_conversion_preserves_session_semantics():
    rows = playwright_cookies(
        [
            {
                "name": "a",
                "value": "b",
                "domain": ".sehuatang.org",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "lax",
                "expirationDate": 2000000000,
            }
        ]
    )
    assert rows[0]["sameSite"] == "Lax" and rows[0]["httpOnly"]
    assert rows[0]["expires"] == 2000000000


def test_cookie_mode_does_not_open_browser():
    auth = AccountAuth(
        "cookie", cookies=[{"name": "a", "value": "b", "domain": ".sehuatang.org"}]
    )
    assert (
        BrowserSessionProvider().login(auth, "https://www.sehuatang.org").cookies
        == auth.cookies
    )


def test_missing_password_fails_before_browser_launch():
    with pytest.raises(ValueError):
        BrowserSessionProvider().login(
            AccountAuth("password"), "https://www.sehuatang.org"
        )


def test_browser_transport_never_follows_credential_redirect():
    import httpx
    from backend.app.modules.sehuatang.adapters.browser import fetch_browser_resource

    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(307, headers={"location": "https://evil.test/"})

    with pytest.raises(ValueError):
        fetch_browser_resource(
            "https://www.sehuatang.org/member.php",
            "POST",
            {},
            b"password=fake",
            "https://www.sehuatang.org",
            httpx.MockTransport(handler),
        )
    assert seen == ["https://www.sehuatang.org/member.php"]
