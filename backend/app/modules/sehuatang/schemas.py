from urllib.parse import urlsplit, parse_qs
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal
import json
from pathlib import Path

DEFAULT_REPLY_MESSAGES = tuple(
    json.loads(
        (
            Path(__file__).resolve().parents[4] / "shared/sehuatang_reply_messages.json"
        ).read_text(encoding="utf-8")
    )
)

# Maintained site identity list, not an arbitrary URL input.
SITE_HOSTS = frozenset(
    {"www.sehuatang.net", "sehuatang.net", "www.sehuatang.org", "sehuatang.org"}
)


def board_id(value: str) -> str:
    value = value.strip()
    if value.isdecimal() and int(value) > 0:
        return str(int(value))
    u = urlsplit(value)
    if (
        u.scheme != "https"
        or u.hostname not in SITE_HOSTS
        or u.port not in (None, 443)
        or u.username
        or u.password
    ):
        raise ValueError("板块必须是本站 HTTPS 地址或正整数 ID")
    import re

    static = re.fullmatch(r"/forum-(\d+)-\d+\.html", u.path)
    fid = static[1] if static else parse_qs(u.query).get("fid", [""])[0]
    if not fid.isdecimal() or int(fid) <= 0:
        raise ValueError("板块链接缺少有效 fid")
    return str(int(fid))


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    base_url: str = "https://www.sehuatang.org"
    auth_mode: Literal["password", "cookie", "browser"] = "cookie"
    username: str | None = Field(None, max_length=200)
    password: str | None = Field(None, max_length=4096)
    question_id: int = Field(0, ge=0, le=7)
    answer: str | None = Field(None, max_length=4096)
    cookies: list[dict] | None = None
    enabled: bool = False
    signin_enabled: bool = True
    reply_enabled: bool = False
    signin_window_start: int = Field(0, ge=0, lt=1440)
    signin_window_end: int = Field(1440, gt=0, le=1440)
    reply_window_start: int = Field(0, ge=0, lt=1440)
    reply_window_end: int = Field(1440, gt=0, le=1440)
    reply_count: int = Field(1, ge=1, le=5)
    board_ids: list[str] = Field(default_factory=list, max_length=20)
    reply_messages: list[str] = Field(
        default_factory=lambda: list(DEFAULT_REPLY_MESSAGES), max_length=100
    )

    @field_validator("name")
    @classmethod
    def valid_name(cls, v):
        if not v.strip():
            raise ValueError("名称不能为空")
        return v.strip()

    @field_validator("base_url")
    @classmethod
    def valid_base(cls, v):
        v = v.removesuffix("/index.php")
        if v.rstrip("/") not in {"https://" + host for host in SITE_HOSTS}:
            raise ValueError("不支持的站点")
        return v.rstrip("/")

    @field_validator("board_ids")
    @classmethod
    def boards(cls, v):
        return list(dict.fromkeys(board_id(x) for x in v))

    @field_validator("reply_messages")
    @classmethod
    def messages(cls, v):
        if any(len(x) > 2000 for x in v):
            raise ValueError("单条回复最多2000字符")
        return list(dict.fromkeys(x for x in v if x.strip()))

    @field_validator("cookies")
    @classmethod
    def valid_cookies(cls, v):
        import time

        if v is None:
            return v
        for c in v:
            if not c.get("name") or not isinstance(c.get("value"), str):
                raise ValueError("Cookie 需要名称和值")
            if str(c.get("domain", "")).lstrip(".") not in SITE_HOSTS:
                raise ValueError("Cookie 域名不属于本站")
            if (
                c.get("expirationDate") is not None
                and float(c["expirationDate"]) < time.time()
            ):
                raise ValueError("Cookie 已过期")
        return v

    @model_validator(mode="after")
    def valid_rules(self):
        if (
            self.signin_window_start >= self.signin_window_end
            or self.reply_window_start >= self.reply_window_end
        ):
            raise ValueError("开始时间必须早于结束时间，暂不支持跨日窗口")
        if self.reply_enabled and (not self.board_ids or not self.reply_messages):
            raise ValueError("请配置板块和回复语句")
        if self.cookies:
            host = urlsplit(self.base_url).hostname
            if any(
                not (
                    host == str(c["domain"]).lstrip(".")
                    or host.endswith("." + str(c["domain"]).lstrip("."))
                )
                for c in self.cookies
            ):
                raise ValueError("Cookie 域名与所选站点不匹配")
        return self


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    base_url: str | None = None
    auth_mode: Literal["password", "cookie", "browser"] | None = None
    username: str | None = None
    password: str | None = None
    question_id: int | None = None
    answer: str | None = None
    cookies: list[dict] | None = None
    enabled: bool | None = None
    signin_enabled: bool | None = None
    reply_enabled: bool | None = None
    signin_window_start: int | None = None
    signin_window_end: int | None = None
    reply_window_start: int | None = None
    reply_window_end: int | None = None
    reply_count: int | None = None
    board_ids: list[str] | None = None
    reply_messages: list[str] | None = None
    clear_password: bool = False
    clear_answer: bool = False
    clear_cookies: bool = False
