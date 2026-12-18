from datetime import date
import pytest
from backend.app.modules.sehuatang.adapters import parsers
from backend.app.modules.sehuatang.schemas import AccountCreate


def html(operation="积分规则", amount="金钱 <span>+1</span>", when="2026-12-18 08:50"):
    return f"<table><tr><td>{operation}</td><td>{amount}</td><td></td><td>{when}</td></tr></table>"


@pytest.mark.parametrize(
    "markup, expected",
    [
        (html(), True),
        (html(when="2026-12-17 08:50"), False),
        (html(when="2026-12-19 08:50"), False),
        (html(amount="金钱 -1"), False),
        (html(amount="金钱 +10"), False),
        (html(amount="威望 +1"), False),
        (html(operation="购买主题"), False),
        (html(when="2026-12-18 99:99"), False),
        ("<p>积分规则 金钱 +1 2026-12-18 08:50</p>", False),
    ],
)
def test_credit_record_requires_matching_row(markup, expected):
    assert parsers.has_daily_visit_credit(markup, date(2026, 12, 18)) is expected


def test_default_reply_pool_does_not_override_custom_or_explicit_empty():
    first = AccountCreate(name="a")
    assert len(first.reply_messages) >= 5
    first.reply_messages.append("custom")
    assert "custom" not in AccountCreate(name="b").reply_messages
    assert AccountCreate(name="c", reply_messages=["自己的回复"]).reply_messages == [
        "自己的回复"
    ]
    assert AccountCreate(name="d", reply_messages=[]).reply_messages == []
