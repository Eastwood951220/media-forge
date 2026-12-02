from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class AccountAuth:
    mode: Literal["password", "cookie"]
    username: str | None = None
    password: str | None = None
    question_id: int = 0
    answer: str | None = None
    cookies: list[dict] = field(default_factory=list)


@dataclass
class SessionData:
    cookies: list[dict]
    user_agent: str
    user_id: str | None = None


@dataclass
class Topic:
    tid: str
    fid: str
    url: str
    title: str


@dataclass
class OperationResult:
    state: Literal[
        "succeeded",
        "already_done",
        "not_submitted",
        "needs_attention",
        "unknown",
        "failed",
    ]
    reason: str
    remote_post_id: str | None = None
    remote_url: str | None = None


@dataclass
class PlannedSlot:
    kind: str
    slot_index: int
    scheduled_at: datetime
    expires_at: datetime
