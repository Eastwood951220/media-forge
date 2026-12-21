from types import SimpleNamespace

import pytest

from backend.app.modules.sehuatang.adapters.docker_chrome import DockerChromeSite
from backend.app.modules.sehuatang.executor import load_session
from backend.app.modules.sehuatang.types import OperationResult, SessionData

BASE = "https://www.sehuatang.org"


def test_browser_session_does_not_decrypt_old_credentials(monkeypatch):
    monkeypatch.setenv("SEHUATANG_CHROME_ACCOUNT_ID", "account-1")
    monkeypatch.setenv("SEHUATANG_CHROME_CDP_URL", "http://chrome:9222")
    site = DockerChromeSite(BASE)
    monkeypatch.setattr(site, "test_session", lambda session: (
        setattr(session, "user_id", "42") or OperationResult("succeeded", "ok")
    ))
    account = SimpleNamespace(id="account-1", auth_mode="browser")
    result = load_session(account, None, site)
    assert result.cookies == [] and result.user_id == "42"


def test_browser_binding_is_required(monkeypatch):
    monkeypatch.setenv("SEHUATANG_CHROME_ACCOUNT_ID", "account-1")
    monkeypatch.setenv("SEHUATANG_CHROME_CDP_URL", "http://chrome:9222")
    with pytest.raises(ValueError, match="绑定"):
        load_session(SimpleNamespace(id="account-2", auth_mode="browser"), None, DockerChromeSite(BASE))


def test_no_direct_http_fallback_when_cdp_missing(monkeypatch):
    monkeypatch.delenv("SEHUATANG_CHROME_CDP_URL", raising=False)
    monkeypatch.setenv("SEHUATANG_CHROME_ACCOUNT_ID", "account-1")
    with pytest.raises(ValueError, match="CDP"):
        load_session(SimpleNamespace(id="account-1", auth_mode="browser"), None, DockerChromeSite(BASE))


def test_browser_get_and_write_gate(monkeypatch):
    site = DockerChromeSite(BASE)
    session = SessionData([], "Chrome", "42")
    calls = []

    from contextlib import contextmanager
    @contextmanager
    def page():
        class Page:
            url = BASE + "/forum.php"
            def goto(self, url, **kw):
                calls.append(url)
                self.url = url
                return SimpleNamespace(status=200)
            def content(self):
                return '<div id="um"><a href="home.php?mod=space&uid=42">用户</a>积分: 9 用户组: Lv4</div>'
            def evaluate(self, *args):
                pytest.fail("must not submit when lease is invalid")
        yield Page()
    monkeypatch.setattr(site, "_page", page)
    assert site.request(session, "GET", "/forum.php").status_code == 200
    assert calls == [BASE + "/forum.php"]
    site.before_submit = lambda: False
    with pytest.raises(ValueError):
        site.request(session, "POST", "/forum.php", data={"message": "test"})
    with pytest.raises(ValueError):
        site.request(session, "GET", "https://example.com/")


def test_browser_account_can_be_configured_without_password_or_cookie(
    client, auth_headers, monkeypatch
):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("SEHUATANG_CHROME_CDP_URL", "http://chrome:9222")
    result = client.post(
        "/api/sehuatang/accounts",
        json={"name": "Chrome", "auth_mode": "browser"},
        headers=auth_headers,
    )
    assert result.status_code == 200
    data = result.json()["data"]
    assert not data["has_password"] and not data["has_cookies"]
    monkeypatch.setenv("SEHUATANG_CHROME_ACCOUNT_ID", data["id"])
    monkeypatch.setattr(DockerChromeSite, "test_session", lambda self, session: (
        setattr(session, "user_id", "42") or OperationResult("succeeded", "ok")
    ))
    result = client.post(
        f"/api/sehuatang/accounts/{data['id']}/test-session", headers=auth_headers
    )
    assert result.status_code == 200
    assert result.json()["data"]["state"] == "succeeded"


@pytest.mark.parametrize("previous_reason", ["会话或站点访问失败，请检测登录状态", "用户暂停"])
def test_successful_login_explains_pause_without_resuming(
    client, auth_headers, db_session, test_user, monkeypatch, previous_reason
):
    from cryptography.fernet import Fernet
    from backend.app.models.sehuatang import SehuatangAccount

    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    a = SehuatangAccount(
        owner_id=test_user.id, name="Chrome", auth_mode="browser",
        enabled=True, paused=True, pause_reason=previous_reason,
    )
    db_session.add(a)
    db_session.commit()
    monkeypatch.setenv("SEHUATANG_CHROME_ACCOUNT_ID", str(a.id))
    monkeypatch.setenv("SEHUATANG_CHROME_CDP_URL", "http://chrome:9222")
    monkeypatch.setattr(DockerChromeSite, "test_session", lambda self, session: (
        setattr(session, "user_id", "42") or OperationResult("succeeded", "ok")
    ))
    r = client.post(f"/api/sehuatang/accounts/{a.id}/test-session", headers=auth_headers)
    assert r.status_code == 200
    assert "恢复自动任务" in r.json()["data"]["reason"]
    db_session.refresh(a)
    assert a.paused and a.session_status == "authenticated"
    if previous_reason == "用户暂停":
        assert a.pause_reason == previous_reason
    else:
        assert a.pause_reason == "登录已确认，请点击恢复自动任务"
