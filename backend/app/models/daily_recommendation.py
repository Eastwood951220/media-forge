import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from shared.database.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from shared.database.types import CompatibleJSON


class DailyRecommendation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "daily_recommendations"
    __table_args__ = (
        UniqueConstraint(
            "event_date",
            "source_key",
            name="uq_daily_recommendations_event_source",
        ),
        Index("idx_daily_recommendations_active_position", "is_active", "position"),
        Index("idx_daily_recommendations_event_date", "event_date"),
        Index("idx_daily_recommendations_movie_id", "movie_id"),
    )

    source_key: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False, default="")
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rating: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    tags: Mapped[list[str]] = mapped_column(CompatibleJSON, nullable=False, default=list)
    labels: Mapped[list[str]] = mapped_column(CompatibleJSON, nullable=False, default=list)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    fetched_date: Mapped[date] = mapped_column(Date, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    movie_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("movies.id", ondelete="SET NULL"),
        nullable=True,
    )
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    storage_task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("storage_main_tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
