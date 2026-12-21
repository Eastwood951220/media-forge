from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from backend.app.models.sehuatang import SehuatangAccount
from .schemas import AccountCreate

PUBLIC_FIELDS = (
    "id",
    "name",
    "base_url",
    "auth_mode",
    "username",
    "question_id",
    "enabled",
    "signin_enabled",
    "reply_enabled",
    "signin_window_start",
    "signin_window_end",
    "reply_window_start",
    "reply_window_end",
    "reply_count",
    "board_ids",
    "reply_messages",
    "session_status",
    "paused",
    "pause_reason",
    "config_version",
)
CONFIG_FIELDS = set(AccountCreate.model_fields) - {"password", "answer", "cookies"}


def serialize_account(row, cipher=None):
    data = {key: getattr(row, key) for key in PUBLIC_FIELDS}
    secret = (
        cipher.decrypt(row.encrypted_credentials)
        if cipher and row.encrypted_credentials
        else {}
    )
    data.update(
        has_password=bool(secret.get("password")),
        has_answer=bool(secret.get("answer")),
        has_cookies=bool(secret.get("cookies")),
        timezone=row.timezone,
    )
    return data


class AccountService:
    def __init__(self, db, cipher):
        self.db, self.cipher = db, cipher

    def get_owned(self, owner_id, account_id):
        row = self.db.scalar(
            select(SehuatangAccount).where(
                SehuatangAccount.id == account_id, SehuatangAccount.owner_id == owner_id
            )
        )
        if row is None:
            raise HTTPException(404, "账号不存在")
        return row

    def _validate(self, values):
        try:
            body = AccountCreate.model_validate(values)
        except ValidationError:
            raise HTTPException(
                422, "配置无效，请检查时间范围、登录凭据、板块与回复语句"
            ) from None
        if body.auth_mode == "password" and (
            not body.username
            or not body.password
            or (body.question_id and not body.answer)
        ):
            raise HTTPException(422, "请填写用户名、密码及所选安全问题的答案")
        if body.auth_mode == "cookie" and not body.cookies:
            raise HTTPException(422, "请提供有效 Cookie JSON 数组")
        return body

    def _save(self, row, values):
        body = self._validate(values)
        secret = {k: getattr(body, k) for k in ("password", "answer", "cookies")}
        if body.auth_mode == "browser":
            secret.update(password=None, answer=None, cookies=None)
        elif body.auth_mode == "cookie":
            secret.update(password=None, answer=None)
        else:
            secret["cookies"] = None
        if not body.question_id:
            secret["answer"] = None
        for key in CONFIG_FIELDS:
            setattr(row, key, getattr(body, key))
        row.encrypted_credentials = self.cipher.encrypt(secret)
        self.db.add(row)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise HTTPException(409, "账号名称已存在") from None
        self.db.refresh(row)
        return row

    def create(self, owner_id, body):
        from backend.app.models.user import User

        self.db.scalar(select(User).where(User.id == owner_id).with_for_update())
        if self.db.scalar(
            select(SehuatangAccount.id)
            .where(SehuatangAccount.owner_id == owner_id)
            .limit(1)
        ):
            raise HTTPException(409, "色花堂只需配置一个账号，请修改已有配置")
        return self._save(SehuatangAccount(owner_id=owner_id), body.model_dump())

    def update(self, owner_id, account_id, body):
        row = self.get_owned(owner_id, account_id)
        values = {key: getattr(row, key) for key in CONFIG_FIELDS}
        values.update(self.cipher.decrypt(row.encrypted_credentials))
        changes = body.model_dump(exclude_unset=True)
        for key in ("password", "answer", "cookies"):
            if changes.pop("clear_" + key, False):
                changes[key] = None
        if changes.get("auth_mode", row.auth_mode) != row.auth_mode:
            values.update(password=None, answer=None, cookies=None)
        values.update(changes)
        # Validate before mutating ORM state so a rejected update cannot dirty the session.
        self._validate(values)
        identity_keys = (
            "password",
            "answer",
            "cookies",
            "auth_mode",
            "base_url",
            "question_id",
            "username",
        )
        previous = {
            key: getattr(row, key)
            for key in ("auth_mode", "base_url", "question_id", "username")
        }
        previous.update(self.cipher.decrypt(row.encrypted_credentials))
        normalized = self._validate(values).model_dump()
        if not normalized["question_id"]:
            normalized["answer"] = None
        if any(previous.get(key) != normalized.get(key) for key in identity_keys):
            row.encrypted_session = None
            row.session_status = "unknown"
        row.config_version += 1
        return self._save(row, values)
