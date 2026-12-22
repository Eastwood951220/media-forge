from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class DailyRecommendationSelection(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class RankingRecommendationRefreshRequest(BaseModel):
    tab: str = Field(min_length=1, max_length=32)
    period: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, max_length=32)
    year: int | None = None


class RecommendationRefreshScheduleItem(BaseModel):
    tab: str = Field(min_length=1, max_length=32)
    enabled: bool = False
    schedule_type: str = Field(default="daily", min_length=1, max_length=20)
    time_of_day: str = Field(default="00:15", min_length=4, max_length=5)
    weekdays: list[int] = Field(default_factory=list, max_length=7)


class RecommendationRefreshScheduleUpdate(BaseModel):
    schedules: list[RecommendationRefreshScheduleItem] = Field(min_length=1, max_length=4)
