from datetime import datetime, date, timezone, timedelta
from random import Random
import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from sqlalchemy import select
from backend.app.models.sehuatang import SehuatangAccount, SehuatangAction
from backend.app.modules.sehuatang.accounts import AccountService
from backend.app.modules.sehuatang.schemas import AccountCreate, AccountUpdate
from backend.app.modules.sehuatang.credentials import CredentialCipher
from backend.app.modules.sehuatang.repository import AccountLeaseStore, ActionRepository
from backend.app.modules.sehuatang.planning_service import ensure_daily_plan
from backend.app.modules.sehuatang.executor import load_session
from backend.app.modules.sehuatang.types import SessionData, OperationResult
from backend.app.modules.sehuatang.adapters.site import SehuatangSite

NOW = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
BASE = "https://www.sehuatang.org"


def test_same_identity_patch_preserves_confirmed_session(
    db_session, test_user, monkeypatch
):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    cipher = CredentialCipher.from_environment()
    svc = AccountService(db_session, cipher)
    a = svc.create(
        test_user.id,
        AccountCreate(name="a", auth_mode="password", username="u", password="sample"),
    )
    a.encrypted_session = cipher.encrypt({"cookies": [], "user_agent": "test"})
    a.session_status = "authenticated"
    db_session.commit()
    old = a.encrypted_session
    svc.update(
        test_user.id,
        a.id,
        AccountUpdate(
            auth_mode="password", question_id=0, clear_answer=True, reply_count=2
        ),
    )
    assert a.encrypted_session == old and a.session_status == "authenticated"


def test_cookie_host_must_match_selected_account():
    with pytest.raises(ValidationError):
        AccountCreate(
            name="x",
            base_url=BASE,
            cookies=[{"name": "a", "value": "b", "domain": "www.sehuatang.net"}],
        )


def test_runtime_drops_expired_cookie():
    seen = []

    def handler(req):
        seen.append(req.headers.get("cookie", ""))
        return httpx.Response(200, text="ok")

    s = SessionData(
        [
            {
                "name": "expired",
                "value": "secret",
                "domain": "www.sehuatang.org",
                "expirationDate": 1,
            }
        ],
        "test",
    )
    SehuatangSite(BASE, httpx.MockTransport(handler)).request(s, "GET", "/index.php")
    assert seen == [""]


def test_write_guard_after_preflight_prevents_post(monkeypatch):
    monkeypatch.setenv("SEHUATANG_WRITES_VERIFIED", "1")
    posts = []

    def handler(req):
        if req.method == "POST":
            posts.append(req.content)
        return httpx.Response(
            200,
            text='<a href="member.php?action=logout">退出</a><form id="signform" method="post" action="plugin.php?id=dd_sign:sign"><input name="formhash" value="token"></form>',
        )

    site = SehuatangSite(BASE, httpx.MockTransport(handler))
    site.before_submit = lambda: False
    result = site.signin(SessionData([], "test"))
    assert result.state == "not_submitted" and posts == []


def test_submission_intent_is_single_winner(db_session, test_user):
    a = SehuatangAccount(owner_id=test_user.id, name="a", enabled=True)
    db_session.add(a)
    db_session.commit()
    ensure_daily_plan(db_session, a, NOW, Random(1))
    action = db_session.scalar(select(SehuatangAction))
    token = AccountLeaseStore.acquire(db_session, a.id, NOW)
    action.lease_owner = token
    action.status = "running"
    db_session.commit()
    ActionRepository.mark_submission_intent(db_session, action.id, token, NOW)
    with pytest.raises(RuntimeError):
        ActionRepository.mark_submission_intent(db_session, action.id, token, NOW)


def test_stale_configuration_repaired_before_plan_reuse(db_session, test_user):
    a = SehuatangAccount(
        owner_id=test_user.id,
        name="a",
        enabled=True,
        signin_enabled=False,
        reply_enabled=True,
        reply_count=2,
    )
    db_session.add(a)
    db_session.commit()
    p = ensure_daily_plan(db_session, a, NOW, Random(1))
    a.reply_count = 1
    a.config_version += 1
    db_session.commit()
    ensure_daily_plan(db_session, a, NOW, Random(2))
    rows = db_session.scalars(
        select(SehuatangAction).where(
            SehuatangAction.plan_id == p.id, SehuatangAction.status == "pending"
        )
    ).all()
    assert len(rows) == 1


def test_password_account_without_session_enters_normal_login():
    class Cipher:
        def decrypt(self, t):
            return {"password": "sample"}

    class Site:
        def test_session(self, s):
            return OperationResult("needs_attention", "普通入口确认")

        def login(self, auth):
            return SessionData([{"name": "auth", "value": "sample"}], "test")

    a = SehuatangAccount(
        auth_mode="password",
        username="u",
        question_id=0,
        encrypted_credentials="cipher",
    )
    assert load_session(a, Cipher(), Site()).cookies[0]["name"] == "auth"


def test_one_edit_only_replans_once(db_session, test_user):
    from backend.app.modules.sehuatang.planning_service import reconcile_remaining_plan

    a = SehuatangAccount(
        owner_id=test_user.id,
        name="edit",
        enabled=True,
        signin_enabled=False,
        reply_enabled=True,
        reply_count=2,
    )
    db_session.add(a)
    db_session.commit()
    p = ensure_daily_plan(db_session, a, NOW, Random(1))
    a.name = "new name"
    a.config_version += 1
    db_session.commit()
    reconcile_remaining_plan(db_session, a, NOW, Random(2))
    rows = db_session.scalars(
        select(SehuatangAction).where(SehuatangAction.plan_id == p.id)
    ).all()
    assert len(rows) == 4 and sum(r.status == "cancelled" for r in rows) == 2


def test_cross_midnight_signin_result_remains_unknown(db_session, test_user):
    a = SehuatangAccount(owner_id=test_user.id, name="midnight", enabled=True)
    db_session.add(a)
    db_session.commit()
    p = ensure_daily_plan(db_session, a, NOW, Random(1))
    action = db_session.scalar(
        select(SehuatangAction).where(
            SehuatangAction.plan_id == p.id, SehuatangAction.kind == "signin"
        )
    )
    tomorrow = NOW + timedelta(days=1)
    token = AccountLeaseStore.acquire(db_session, a.id, tomorrow)
    result = OperationResult("already_done", "today signed")
    ActionRepository.finish(db_session, action.id, token, result, tomorrow)
    db_session.refresh(action)
    assert (
        result.state == "unknown"
        and action.status == "unknown"
        and action.confirmed_at is None
    )
