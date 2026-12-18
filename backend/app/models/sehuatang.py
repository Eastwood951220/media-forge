"""Site-specific automation state; no credentials leave these encrypted columns."""

import uuid
from datetime import date, datetime
from sqlalchemy import (
    Boolean,
    false,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from shared.database.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from shared.database.types import CompatibleJSON


class SehuatangAccount(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sehuatang_accounts"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_sehuatang_owner_name"),
        UniqueConstraint("owner_id", name="uq_sehuatang_single_owner"),
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    site_key: Mapped[str] = mapped_column(String(30), default="sehuatang")
    base_url: Mapped[str] = mapped_column(
        String(200), default="https://www.sehuatang.org"
    )
    auth_mode: Mapped[str] = mapped_column(String(20), default="cookie")
    username: Mapped[str | None] = mapped_column(String(200), nullable=True)
    question_id: Mapped[int] = mapped_column(Integer, default=0)
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    encrypted_session: Mapped[str | None] = mapped_column(Text, nullable=True)
    session_ua: Mapped[str | None] = mapped_column(Text, nullable=True)
    session_status: Mapped[str] = mapped_column(String(30), default="unknown")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    signin_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reply_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Shanghai")
    signin_window_start: Mapped[int] = mapped_column(Integer, default=0)
    signin_window_end: Mapped[int] = mapped_column(Integer, default=1440)
    reply_window_start: Mapped[int] = mapped_column(Integer, default=0)
    reply_window_end: Mapped[int] = mapped_column(Integer, default=1440)
    reply_count: Mapped[int] = mapped_column(Integer, default=1)
    board_ids: Mapped[list] = mapped_column(CompatibleJSON, default=list)
    reply_messages: Mapped[list] = mapped_column(CompatibleJSON, default=list)
    config_version: Mapped[int] = mapped_column(Integer, default=1)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    pause_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_operation_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SehuatangDailyPlan(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sehuatang_daily_plans"
    __table_args__ = (
        UniqueConstraint("account_id", "local_date", name="uq_sehuatang_account_day"),
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sehuatang_accounts.id", ondelete="SET NULL"), nullable=True
    )
    local_date: Mapped[date] = mapped_column(Date)
    timezone_snapshot: Mapped[str] = mapped_column(String(50), default="Asia/Shanghai")
    config_version: Mapped[int] = mapped_column(Integer, default=1)
    planned_reply_count: Mapped[int] = mapped_column(Integer, default=0)
    planning_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class SehuatangAction(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sehuatang_actions"
    __table_args__ = (
        UniqueConstraint(
            "plan_id", "kind", "slot_index", name="uq_sehuatang_plan_slot"
        ),
        UniqueConstraint(
            "account_id", "local_date", "tid", name="uq_sehuatang_reply_day_tid"
        ),
        Index("idx_sehuatang_action_due", "status", "scheduled_at"),
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sehuatang_daily_plans.id"))
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sehuatang_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    account_name_snapshot: Mapped[str] = mapped_column(String(200))
    local_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))
    slot_index: Mapped[int] = mapped_column(Integer)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    manual_requested: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lease_owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    board_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tid: Mapped[str | None] = mapped_column(String(30), nullable=True)
    message_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    remote_post_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    remote_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    safe_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class SehuatangAccountLease(Base):
    __tablename__ = "sehuatang_account_leases"
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sehuatang_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    token: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SehuatangWeeklyPlan(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sehuatang_weekly_plans"
    __table_args__ = (
        UniqueConstraint("account_id", "week_start", name="uq_sehuatang_account_week"),
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sehuatang_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    week_start: Mapped[date] = mapped_column(Date)
    rest_days: Mapped[list] = mapped_column(CompatibleJSON, default=list)
    planning_note: Mapped[str | None] = mapped_column(Text, nullable=True)
