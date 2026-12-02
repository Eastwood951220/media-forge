from backend.app.modules.sehuatang.adapters.parsers import (
    parse_topics,
    parse_login_state,
    parse_signin_state,
)


def test_first_page_topics_exclude_sticky_and_closed():
    # Synthetic Discuz fixture, not a captured production page.
    html = """<tbody id="stickthread_1"><a class="s xst" href="forum.php?mod=viewthread&tid=1">sticky</a></tbody>
    <tbody id="normalthread_2"><a class="s xst" href="forum.php?mod=viewthread&tid=2">normal</a></tbody>
    <tbody id="normalthread_3"><img src="folder_lock.gif"><a class="s xst" href="forum.php?mod=viewthread&tid=3">closed</a></tbody>"""
    assert [x.tid for x in parse_topics(html, "103", "https://www.sehuatang.net")] == [
        "2"
    ]


def test_login_page_and_unknown_never_report_success():
    assert parse_login_state('<input name="password">') == "anonymous"
    assert parse_login_state("<html>hello</html>") == "unknown"
    assert (
        parse_login_state('<a href="member.php?mod=logging&action=logout">退出</a>')
        == "authenticated"
    )
    assert (
        parse_signin_state('<a class="ddpc_sign_btn_grey">今日已签到</a>') == "signed"
    )
    assert parse_signin_state("<html>ok</html>") == "unknown"


def test_captcha_script_reference_does_not_override_authenticated_state():
    assert (
        parse_login_state(
            '<script src="captcha.js"></script><a href="member.php?action=logout">退出</a>'
        )
        == "authenticated"
    )
