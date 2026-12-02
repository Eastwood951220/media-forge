import json
import os
from cryptography.fernet import Fernet, InvalidToken


class CredentialUnavailable(ValueError):
    pass


class CredentialCipher:
    def __init__(self, key: str):
        try:
            self.fernet = Fernet(key.encode())
        except (ValueError, TypeError):
            raise CredentialUnavailable("请配置有效的 FORUM_CREDENTIAL_KEY") from None

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("FORUM_CREDENTIAL_KEY", ""))

    def encrypt(self, payload: dict) -> str:
        return self.fernet.encrypt(
            json.dumps(payload, ensure_ascii=False).encode()
        ).decode()

    def decrypt(self, token: str) -> dict:
        try:
            return json.loads(self.fernet.decrypt(token.encode()))
        except (InvalidToken, ValueError, TypeError):
            raise CredentialUnavailable(
                "凭据无法解密，请核对密钥或重新配置账号"
            ) from None
