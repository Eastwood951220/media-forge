import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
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


class RecommendationRankingItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Cached card snapshot for the playback, TOP250 and category ranking tabs."""

    __tablename__ = "recommendation_ranking_items"
    __table_args__ = (
        UniqueConstraint(
            "tab",
            "filter_key",
            "source_key",
            name="uq_recommendation_ranking_items_filter_source",
        ),
        Index(
            "idx_recommendation_ranking_items_filter_position",
            "tab",
            "filter_key",
            "position",
        ),
        Index(
            "idx_recommendation_ranking_items_movie_id",
            "movie_id",
        ),
    )

    tab: Mapped[str] = mapped_column(Text, nullable=False)
    filter_key: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_key: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False, default="")
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rating: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    tags: Mapped[list[str]] = mapped_column(CompatibleJSON, nullable=False, default=list)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    movie_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("movies.id", ondelete="SET NULL"),
        nullable=True,
    )
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    storage_task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("storage_main_tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
