from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.database.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from shared.database.types import CompatibleJSON


class RecommendationRefreshSchedule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Per-tab automatic refresh configuration for the recommendation module."""

    __tablename__ = "recommendation_refresh_schedules"

    tab: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    schedule_type: Mapped[str] = mapped_column(String(20), nullable=False, default="daily")
    time_of_day: Mapped[str] = mapped_column(String(5), nullable=False, default="00:15")
    weekdays: Mapped[list[int]] = mapped_column(CompatibleJSON, nullable=False, default=list)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_message: Mapped[str | None] = mapped_column(Text, nullable=True)
