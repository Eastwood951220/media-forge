import pytest
import httpx
from backend.app.modules.sehuatang.adapters.parsers import parse_login_state
from backend.app.modules.sehuatang.adapters.site import SehuatangSite
from backend.app.modules.sehuatang.types import SessionData

# Synthetic fixtures informed by screenshots, not captured live DOM.
HEADER = '<div id="um"><a href="home.php?mod=space&uid=42">用户</a><span>积分: 90</span><span>用户组: Lv4 锋芒毕露</span></div>'
CREDIT = '<div id="ct"><ul class="creditl"><li>金钱: 785</li><li>积分: 90</li><li>色币: 0</li><li>评分: 6</li></ul></div>'


@pytest.mark.parametrize("amount", ["785", "0", "-1", "1,234"])
def test_personal_credit_balances_are_login_evidence(amount):
    markup = CREDIT.replace("785", amount)
    assert parse_login_state(markup, credit_page=True) == "authenticated"
    assert parse_login_state(markup) == "unknown"


def test_header_account_identity_credit_and_group_are_login_evidence():
    assert parse_login_state(HEADER) == "authenticated"
    assert (
        parse_login_state(HEADER.replace('id="um"', 'id="postmessage_42"')) == "unknown"
    )
    assert (
        parse_login_state(
            HEADER.replace("home.php?mod=space&uid=42", "forum.php?tid=42")
        )
        == "unknown"
    )
    assert parse_login_state(HEADER.replace("积分: 90", "积分: --")) == "unknown"


@pytest.mark.parametrize(
    "markup,state",
    [
        ('<input name="password">' + CREDIT, "anonymous"),
        ('<form id="challenge-form"></form>' + CREDIT + HEADER, "blocked"),
        ("<p>金钱: 785 积分: 90</p>", "unknown"),
        (
            '<div id="ct"><table><tr><td>金钱: 785 积分: 90</td></tr></table></div>',
            "unknown",
        ),
        ('<div id="ct"><script>金钱: 785 积分: 90</script></div>', "unknown"),
        ('<div id="ct"><div class="t_f">金钱: 785 积分: 90</div></div>', "unknown"),
        (CREDIT.replace("785", "--"), "unknown"),
        (CREDIT.replace("积分: 90", "评分: 90"), "unknown"),
    ],
)
def test_credit_login_evidence_rejects_ambiguous_pages(markup, state):
    assert parse_login_state(markup, credit_page=True) == state


def test_session_prefers_personal_credit_page_and_preserves_known_uid():
    seen = []

    def handler(r):
        seen.append(str(r.url))
        return httpx.Response(200, text=CREDIT)

    site = SehuatangSite("https://www.sehuatang.org", httpx.MockTransport(handler))
    session = SessionData([], "test", "42")
    assert site.test_session(session).state == "succeeded"
    assert len(seen) == 1 and "showcredit=1" in seen[0]
    assert session.user_id == "42"


def test_unknown_credit_page_falls_back_to_account_header():
    seen = []

    def handler(r):
        seen.append(r.url.path)
        return httpx.Response(
            200, text=HEADER if r.url.path == "/index.php" else "<p>未知模板</p>"
        )

    site = SehuatangSite("https://www.sehuatang.org", httpx.MockTransport(handler))
    session = SessionData([], "test")
    assert site.test_session(session).state == "succeeded"
    assert session.user_id == "42" and seen == ["/home.php", "/index.php"]


def test_credit_challenge_does_not_fall_back():
    seen = []

    def handler(r):
        seen.append(r.url.path)
        return httpx.Response(200, text='<form id="challenge-form"></form>')

    site = SehuatangSite("https://www.sehuatang.org", httpx.MockTransport(handler))
    assert site.test_session(SessionData([], "test")).state == "needs_attention"
    assert seen == ["/home.php"]
