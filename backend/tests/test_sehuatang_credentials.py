import pytest
from cryptography.fernet import Fernet
from backend.app.modules.sehuatang.credentials import (
    CredentialCipher,
    CredentialUnavailable,
)


def test_cipher_authenticates_and_never_stores_plaintext(monkeypatch):
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    cipher = CredentialCipher.from_environment()
    token = cipher.encrypt({"password": "unique secret", "answer": " answer "})
    assert "unique secret" not in token
    assert cipher.decrypt(token)["answer"] == " answer "
    monkeypatch.setenv("FORUM_CREDENTIAL_KEY", Fernet.generate_key().decode())
    with pytest.raises(CredentialUnavailable):
        CredentialCipher.from_environment().decrypt(token)


def test_missing_key_does_not_crash_import(monkeypatch):
    monkeypatch.delenv("FORUM_CREDENTIAL_KEY", raising=False)
    with pytest.raises(CredentialUnavailable):
        CredentialCipher.from_environment()
