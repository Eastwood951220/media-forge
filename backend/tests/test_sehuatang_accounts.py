import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import ValidationError
from backend.app.modules.sehuatang.credentials import CredentialCipher
from backend.app.modules.sehuatang.schemas import AccountCreate, AccountUpdate
from backend.app.modules.sehuatang.accounts import AccountService, serialize_account


def service(db, monkeypatch):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    return AccountService(db, CredentialCipher.from_environment())


def test_account_secrets_preserved_without_echo(
    db_session, test_user, other_user, monkeypatch
):
    svc = service(db_session, monkeypatch)
    row = svc.create(
        test_user.id,
        AccountCreate(
            name="test",
            auth_mode="password",
            username="name",
            password="secret",
            question_id=1,
            answer=" answer ",
        ),
    )
    row = svc.update(test_user.id, row.id, AccountUpdate(name="changed"))
    assert svc.cipher.decrypt(row.encrypted_credentials)["answer"] == " answer "
    output = serialize_account(row, svc.cipher)
    assert output["has_password"] and output["has_answer"]
    assert (
        not {
            "password",
            "answer",
            "cookies",
            "encrypted_credentials",
            "encrypted_session",
        }
        & output.keys()
    )
    with pytest.raises(HTTPException) as e:
        svc.get_owned(other_user.id, row.id)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):
        svc.create(
            test_user.id,
            AccountCreate(
                name="changed",
                auth_mode="cookie",
                cookies=[
                    {"name": "auth", "value": "abc", "domain": "www.sehuatang.org"}
                ],
            ),
        )


def test_invalid_configuration_rejected():
    with pytest.raises(ValidationError):
        AccountCreate(name="x", reply_enabled=True, board_ids=[], reply_messages=[])
    with pytest.raises(ValidationError):
        AccountCreate(name="x", signin_window_start=1440)
    with pytest.raises(ValidationError):
        AccountCreate(name="x", reply_count=6)
    with pytest.raises(ValidationError):
        AccountCreate(
            name="x", cookies=[{"name": "x", "value": "a", "domain": "evil.test"}]
        )


def test_switching_mode_requires_credentials_and_clears_session(
    db_session, test_user, monkeypatch
):
    svc = service(db_session, monkeypatch)
    row = svc.create(
        test_user.id,
        AccountCreate(
            name="test",
            cookies=[{"name": "auth", "value": "abc", "domain": "www.sehuatang.org"}],
        ),
    )
    with pytest.raises(HTTPException):
        svc.update(test_user.id, row.id, AccountUpdate(auth_mode="password"))
    row = svc.update(
        test_user.id,
        row.id,
        AccountUpdate(auth_mode="password", username="user", password="secret"),
    )
    assert not svc.cipher.decrypt(row.encrypted_credentials).get("cookies")
    assert row.encrypted_session is None


def test_user_provided_index_entry_is_canonical_default():
    assert AccountCreate(name="x").base_url == "https://www.sehuatang.org"
    assert (
        AccountCreate(name="x", base_url="https://www.sehuatang.org/index.php").base_url
        == "https://www.sehuatang.org"
    )


def test_static_board_links_normalize():
    body = AccountCreate(
        name="x", board_ids=["https://www.sehuatang.org/forum-103-1.html", "103"]
    )
    assert body.board_ids == ["103"]


def test_only_one_account_per_owner(db_session, test_user, other_user, monkeypatch):
    svc = service(db_session, monkeypatch)
    svc.create(
        test_user.id,
        AccountCreate(
            name="first", auth_mode="password", username="u", password="fake"
        ),
    )
    with pytest.raises(HTTPException) as exc:
        svc.create(
            test_user.id,
            AccountCreate(
                name="second", auth_mode="password", username="u2", password="fake"
            ),
        )
    assert exc.value.status_code == 409
    assert svc.create(
        other_user.id,
        AccountCreate(
            name="other user", auth_mode="password", username="u", password="fake"
        ),
    ).id
