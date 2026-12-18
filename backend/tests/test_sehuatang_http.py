import pytest
import httpx
from backend.app.modules.sehuatang.adapters.urls import (
    validate_target,
    normalize_board,
    public_addresses,
)
from backend.app.modules.sehuatang.adapters.site import SehuatangSite
from backend.app.modules.sehuatang.types import SessionData, Topic

BASE = "https://www.sehuatang.net"


@pytest.mark.parametrize(
    "url",
    [
        "http://www.sehuatang.net/",
        "https://evil.test/",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://user@www.sehuatang.net/",
        "https://www.sehuatang.net:123/",
        "https://www.sehuatang.org/",
    ],
)
def test_rejects_unsafe_targets(url):
    with pytest.raises(ValueError):
        validate_target(url, BASE)


def test_dns_private_and_rebinding_pinned(monkeypatch):
    monkeypatch.setattr(
        "socket.getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("10.0.0.1", 443))]
    )
    with pytest.raises(ValueError):
        public_addresses("www.sehuatang.net")


def test_first_page_only_redirect_validation_and_unverified_writes(monkeypatch):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.path == "/forum.php":
            return httpx.Response(200, text='<input name="password">')
        return httpx.Response(302, headers={"location": "https://evil.test/"})

    site = SehuatangSite(BASE, transport=httpx.MockTransport(handler))
    session = SessionData([], "test-agent")
    assert site.list_topics(session, ["103", "104"]) == []
    assert len(seen) == 2 and all("page=1" in x for x in seen)
    assert (
        site.reply(
            session,
            Topic("2", "103", BASE + "/forum.php?mod=viewthread&tid=2", "x"),
            "test",
        ).state
        == "needs_attention"
    )
    assert len(seen) == 2
    with pytest.raises(ValueError):
        site.test_session(session)
    assert normalize_board(BASE + "/forum.php?mod=forumdisplay&fid=103", BASE) == "103"


def test_daily_visit_uses_get_and_confirms_credit(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    seen = []
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()

    def handler(request):
        seen.append((request.method, request.url.path))
        text = '<a href="member.php?action=logout">退出</a>'
        if request.url.path == "/home.php":
            text += f"<table><tr><td>积分规则</td><td>金钱 <span>+1</span></td><td></td><td>{today} 08:50</td></tr></table>"
        return httpx.Response(200, text=text)

    monkeypatch.delenv("SEHUATANG_WRITES_VERIFIED", raising=False)
    result = SehuatangSite(BASE, transport=httpx.MockTransport(handler)).signin(
        SessionData([], "test")
    )
    assert result.state in ("succeeded", "already_done")
    assert seen == [("GET", "/forum.php"), ("GET", "/home.php")]
    assert "1" in result.reason


@pytest.mark.parametrize(
    "body,state",
    [
        ('<input name="password">', "needs_attention"),
        ("<div>人机验证</div>", "needs_attention"),
        ('<a href="member.php?action=logout">退出</a><table></table>', "unknown"),
    ],
)
def test_daily_visit_never_assumes_credit(body, state):
    site = SehuatangSite(
        BASE, transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body))
    )
    assert site.signin(SessionData([], "test")).state == state


def test_unattributed_pid_never_counts_as_success(monkeypatch):
    from backend.app.modules.sehuatang.types import Topic

    monkeypatch.setenv("SEHUATANG_WRITES_VERIFIED", "1")

    def handler(req):
        if req.method == "POST":
            return httpx.Response(200, text="error: see pid=123")
        return httpx.Response(
            200,
            text='<a href="member.php?action=logout">退出</a><input name="formhash" value="token"><button id="fastpostsubmit"></button><td id="postmessage_123">same text</td>',
        )

    site = SehuatangSite(BASE, httpx.MockTransport(handler))
    result = site.reply(
        SessionData([], "test"),
        Topic("2", "103", BASE + "/forum.php?tid=2", "x"),
        "same text",
    )
    assert result.state == "unknown"


def test_trusted_reply_locator_survives_readback_failure(monkeypatch):
    monkeypatch.setenv("SEHUATANG_WRITES_VERIFIED", "1")
    from backend.app.modules.sehuatang.types import Topic

    posted = []

    def handler(req):
        if req.method == "POST":
            posted.append(True)
            return httpx.Response(
                200,
                json={
                    "code": "post_reply_succeed",
                    "tid": "2",
                    "pid": "123",
                    "uid": "42",
                },
            )
        if posted:
            raise OSError("read failed")
        return httpx.Response(
            200,
            text='<a href="member.php?action=logout">退出</a><input name="formhash" value="token"><button id="fastpostsubmit"></button>',
        )

    session = SessionData([], "test")
    session.user_id = "42"
    result = SehuatangSite(BASE, httpx.MockTransport(handler)).reply(
        session, Topic("2", "103", BASE + "/forum.php?tid=2", "x"), "sample"
    )
    assert result.state == "unknown" and result.remote_post_id == "123"


def test_daily_visit_cross_midnight_stays_unknown(monkeypatch):
    from datetime import datetime as RealDatetime
    from backend.app.modules.sehuatang.adapters import site as module

    times = iter(
        [
            RealDatetime.fromisoformat("2026-12-18T23:59:59+08:00"),
            RealDatetime.fromisoformat("2026-12-19T00:00:01+08:00"),
        ]
    )

    class Clock:
        @staticmethod
        def now(tz):
            return next(times)

    monkeypatch.setattr(module, "datetime", Clock)
    body = '<a href="member.php?action=logout">退出</a><table><tr><td>积分规则</td><td>金钱 +1</td><td></td><td>2026-12-19 00:00</td></tr></table>'
    site = SehuatangSite(
        BASE, httpx.MockTransport(lambda r: httpx.Response(200, text=body))
    )
    assert site.signin(SessionData([], "test")).state == "unknown"
