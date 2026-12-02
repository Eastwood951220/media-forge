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


def test_verified_plain_signin_form_and_post_readback(monkeypatch):
    monkeypatch.setenv("SEHUATANG_WRITES_VERIFIED", "1")
    submitted = []

    def handler(request):
        if request.method == "POST":
            submitted.append(request.content)
            return httpx.Response(200, text="ok")
        text = '<a href="member.php?action=logout">退出</a>'
        text += (
            '<a class="ddpc_sign_btn_grey">今日已签到</a>'
            if submitted
            else '<form id="signform" method="post" action="plugin.php?id=dd_sign:sign"><input name="formhash" value="test-token"><button name="signsubmit" value="yes">签到</button></form>'
        )
        return httpx.Response(200, text=text)

    result = SehuatangSite(BASE, transport=httpx.MockTransport(handler)).signin(
        SessionData([], "test")
    )
    assert result.state in ("succeeded", "already_done") and len(submitted) == 1
    assert b"formhash=test-token" in submitted[0]
