from datetime import datetime, timezone, timedelta
from random import Random
from sqlalchemy import select
from cryptography.fernet import Fernet
from backend.app.modules.sehuatang.executor import execute_action
from backend.app.modules.sehuatang.repository import AccountLeaseStore
from backend.app.modules.sehuatang.credentials import CredentialCipher
from backend.app.modules.sehuatang.types import OperationResult, Topic
from backend.app.models.sehuatang import SehuatangAccount, SehuatangAction
from backend.app.modules.sehuatang.planning_service import ensure_daily_plan

NOW = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)


class Site:
    writes = []

    def __init__(self, *a):
        pass

    def test_session(self, s):
        return OperationResult("succeeded", "ok")

    def list_topics(self, s, fids):
        return [Topic("1", "103", "https://www.sehuatang.org/forum.php?tid=1", "x")]

    def check_topic(self, s, t):
        return OperationResult("succeeded", "ok")

    def reply(self, s, t, m):
        self.writes.append((t.tid, m))
        return OperationResult("unknown", "timeout")

    def verify(self, *a):
        return OperationResult("unknown", "no evidence")


def test_unknown_submission_is_not_replayed(db_session, test_user, monkeypatch):
    monkeypatch.setenv("SEHUATANG_WRITES_VERIFIED", "1")
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    cipher = CredentialCipher.from_environment()
    a = SehuatangAccount(
        owner_id=test_user.id,
        name="a",
        enabled=True,
        signin_enabled=False,
        reply_enabled=True,
        board_ids=["103"],
        reply_messages=["hello"],
        encrypted_credentials=cipher.encrypt(
            {
                "cookies": [
                    {"name": "auth", "value": "test", "domain": "www.sehuatang.org"}
                ]
            }
        ),
    )
    db_session.add(a)
    db_session.commit()
    plan = ensure_daily_plan(db_session, a, NOW, Random(1))
    action = db_session.scalar(select(SehuatangAction))
    action.scheduled_at = NOW - timedelta(seconds=1)
    db_session.commit()
    Site.writes = []
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=db_session.get_bind())
    execute_action(
        action.id,
        session_factory=factory,
        site_factory=Site,
        cipher=cipher,
        clock=lambda: NOW,
        rng=Random(1),
    )
    # Use a fresh session: executor owns and closes its sessions.
    execute_action(
        action.id,
        session_factory=factory,
        site_factory=Site,
        cipher=cipher,
        clock=lambda: NOW,
        rng=Random(1),
    )
    assert Site.writes == [("1", "hello")]
    db_session.refresh(action)
    assert action.status == "unknown" and action.submitted_at is not None


def test_lease_token_prevents_stale_release(db_session, test_user):
    a = SehuatangAccount(owner_id=test_user.id, name="a")
    db_session.add(a)
    db_session.commit()
    token = AccountLeaseStore.acquire(db_session, a.id, NOW, 1)
    assert token and AccountLeaseStore.acquire(db_session, a.id, NOW) is None
    newer = AccountLeaseStore.acquire(db_session, a.id, NOW + timedelta(seconds=2))
    assert newer and newer != token
    AccountLeaseStore.release(db_session, a.id, token)
    assert AccountLeaseStore.renew(db_session, a.id, newer, NOW + timedelta(seconds=2))


def test_verification_challenge_pauses_immediately(db_session, test_user, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    cipher = CredentialCipher.from_environment()
    a = SehuatangAccount(
        owner_id=test_user.id,
        name="challenge",
        enabled=True,
        signin_enabled=True,
        encrypted_credentials=cipher.encrypt({"cookies": []}),
    )
    db_session.add(a)
    db_session.commit()
    ensure_daily_plan(db_session, a, NOW, Random(1))
    action = db_session.scalar(select(SehuatangAction))
    action.scheduled_at = NOW
    db_session.commit()

    class ChallengeSite(Site):
        def test_session(self, s):
            return OperationResult("needs_attention", "需要人工验证")

    execute_action(
        action.id,
        session_factory=sessionmaker(bind=db_session.get_bind()),
        site_factory=ChallengeSite,
        cipher=cipher,
        clock=lambda: NOW,
        rng=Random(1),
    )
    db_session.refresh(action)
    db_session.refresh(a)
    assert action.status == "needs_attention" and a.paused and action.attempt_count == 1


def test_unverified_reply_skips_without_pausing_account_or_browser(
    db_session, test_user, monkeypatch
):
    from sqlalchemy.orm import sessionmaker
    monkeypatch.delenv("SEHUATANG_WRITES_VERIFIED", raising=False)
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    account = SehuatangAccount(
        owner_id=test_user.id, name="chrome", auth_mode="browser",
        enabled=True, signin_enabled=False, reply_enabled=True,
        session_status="authenticated", board_ids=["103"], reply_messages=["hello"],
    )
    db_session.add(account)
    db_session.commit()
    ensure_daily_plan(db_session, account, NOW, Random(1))
    action = db_session.scalar(select(SehuatangAction))
    action.scheduled_at = NOW
    db_session.commit()

    def forbidden_browser(*args):
        raise AssertionError("unverified reply should not connect to the site")
    execute_action(
        action.id,
        session_factory=sessionmaker(bind=db_session.get_bind()),
        site_factory=forbidden_browser,
        cipher=CredentialCipher.from_environment(),
        clock=lambda: NOW,
        rng=Random(1),
    )
    db_session.refresh(action)
    db_session.refresh(account)
    assert action.status == "skipped"
    assert action.submitted_at is None and action.attempt_count == 0
    assert not account.paused and account.session_status == "authenticated"
