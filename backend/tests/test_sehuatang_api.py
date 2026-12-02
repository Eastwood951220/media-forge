from cryptography.fernet import Fernet
from backend.app.models.sehuatang import SehuatangAccount


def test_account_api_owner_and_secrets(
    client, auth_headers, monkeypatch, other_user, db_session
):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    body = {
        "name": "test",
        "auth_mode": "cookie",
        "cookies": [
            {"name": "auth", "value": "SECRET_TEST", "domain": "www.sehuatang.org"}
        ],
    }
    r = client.post("/api/sehuatang/accounts", json=body, headers=auth_headers)
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["has_cookies"] and "SECRET_TEST" not in r.text
    account_id = data["id"]
    assert (
        client.get("/api/sehuatang/accounts", headers=auth_headers).json()["data"][
            "items"
        ][0]["id"]
        == account_id
    )
    other = SehuatangAccount(owner_id=other_user.id, name="other")
    db_session.add(other)
    db_session.commit()
    assert (
        client.get(
            "/api/sehuatang/accounts/" + str(other.id), headers=auth_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/sehuatang/accounts/{account_id}/signin", headers=auth_headers
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/sehuatang/accounts/{account_id}/pause", headers=auth_headers
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/sehuatang/accounts/{account_id}/actions", headers=auth_headers
        ).status_code
        == 200
    )


def test_missing_key_module_unavailable_not_app_crash(
    client, auth_headers, monkeypatch
):
    monkeypatch.delenv("FORUM_CREDENTIAL_KEY", raising=False)
    r = client.get("/api/sehuatang/accounts", headers=auth_headers)
    assert r.status_code == 200 and not r.json()["data"]["credential_key_ready"]
    assert (
        client.post(
            "/api/sehuatang/accounts", headers=auth_headers, json={"name": "x"}
        ).status_code
        == 503
    )
    assert client.get("/api/sehuatang/accounts").status_code in (401, 403)


def test_validation_errors_never_echo_secrets(client, auth_headers, monkeypatch):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    # Model-level validation errors otherwise carry the entire credential-bearing input.
    r = client.post(
        "/api/sehuatang/accounts",
        headers=auth_headers,
        json={"name": "x", "password": "SECRET_MUST_NOT_ECHO", "reply_enabled": True},
    )
    assert r.status_code == 422
    assert "SECRET_MUST_NOT_ECHO" not in r.text


def test_daily_history_includes_deleted_account_and_is_owner_scoped(
    client, auth_headers, db_session, test_user, other_user
):
    from datetime import date, datetime, timezone
    from backend.app.models.sehuatang import SehuatangDailyPlan, SehuatangAction

    p = SehuatangDailyPlan(account_id=None, local_date=date(2026, 12, 2))
    db_session.add(p)
    db_session.commit()
    now = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
    for owner, name in [
        (test_user.id, "deleted account"),
        (other_user.id, "PRIVATE_OTHER"),
    ]:
        db_session.add(
            SehuatangAction(
                plan_id=p.id,
                account_id=None,
                owner_id=owner,
                account_name_snapshot=name,
                local_date=date(2026, 12, 2),
                kind="reply",
                slot_index=0 if owner == test_user.id else 1,
                scheduled_at=now,
                expires_at=now,
                status="unknown",
                message_snapshot="sample",
            )
        )
    db_session.commit()
    r = client.get(
        "/api/sehuatang/actions?local_date=2026-12-02&kind=reply&status=unknown",
        headers=auth_headers,
    )
    assert r.status_code == 200
    assert (
        r.json()["data"]["total"] == 1
        and r.json()["data"]["items"][0]["account_name_snapshot"] == "deleted account"
    )
    assert "PRIVATE_OTHER" not in r.text
    assert (
        client.get(
            "/api/sehuatang/actions?local_date=2026-12-01", headers=auth_headers
        ).json()["data"]["total"]
        == 0
    )
    assert (
        client.get(
            "/api/sehuatang/actions?local_date=bad", headers=auth_headers
        ).status_code
        == 422
    )


def test_yesterday_signin_cannot_be_confirmed_by_today_state(
    client, auth_headers, db_session, test_user, monkeypatch
):
    from datetime import timedelta, datetime, timezone
    from backend.app.modules.sehuatang.planner import TZ
    from backend.app.models.sehuatang import SehuatangDailyPlan, SehuatangAction
    from backend.app.modules.sehuatang.types import OperationResult

    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    a = SehuatangAccount(owner_id=test_user.id, name="past")
    db_session.add(a)
    db_session.commit()
    day = datetime.now(timezone.utc).astimezone(TZ).date() - timedelta(days=1)
    p = SehuatangDailyPlan(account_id=a.id, local_date=day)
    db_session.add(p)
    db_session.commit()
    timestamp = datetime.now(timezone.utc) - timedelta(days=1)
    action = SehuatangAction(
        plan_id=p.id,
        account_id=a.id,
        owner_id=test_user.id,
        account_name_snapshot="past",
        local_date=day,
        kind="signin",
        slot_index=0,
        status="unknown",
        scheduled_at=timestamp,
        expires_at=timestamp,
    )
    db_session.add(action)
    db_session.commit()
    monkeypatch.setattr(
        "backend.app.modules.sehuatang.router.load_session", lambda *a: None
    )
    monkeypatch.setattr(
        "backend.app.modules.sehuatang.router.SehuatangSite.verify",
        lambda *a: OperationResult("already_done", "today signed"),
    )
    r = client.post(
        f"/api/sehuatang/accounts/{a.id}/actions/{action.id}/verify",
        headers=auth_headers,
    )
    assert r.status_code == 200 and r.json()["data"]["state"] == "unknown"
