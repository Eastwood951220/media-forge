"""Durable state for storage/STRM/scraping/Jellyfin linkage."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.database.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from shared.database.types import CompatibleJSON


class MediaLinkageJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "media_linkage_jobs"
    __table_args__ = (Index("idx_media_linkage_due", "status", "next_run_at"),)

    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    source_key: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    source_storage_task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("storage_main_tasks.id", ondelete="SET NULL"), nullable=True,
    )
    status: Mapped[str] = mapped_column(String(30), default="queued")
    step: Mapped[str] = mapped_column(String(30), default="generate")
    config_snapshot: Mapped[dict] = mapped_column(CompatibleJSON, default=dict)
    movie_ids: Mapped[list] = mapped_column(CompatibleJSON, default=list)
    context: Mapped[dict] = mapped_column(CompatibleJSON, default=dict)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
