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
