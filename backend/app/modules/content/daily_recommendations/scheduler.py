from __future__ import annotations

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.modules.content.daily_recommendations.service import (
    RecommendationFetchError,
    RecommendationRefreshInProgress,
    TZ,
    local_today,
    prune_daily_recommendations,
    refresh_daily_recommendations,
    rollover_recommendations,
)
from shared.database.session import get_session_factory

logger = logging.getLogger(__name__)

_TODAY_LABELS = {"today_new", "today_first"}


class DailyRecommendationScheduler:
    """Run the daily rollover/refresh and clean up expired recommendation data."""

    def __init__(self) -> None:
        self.scheduler = BackgroundScheduler(timezone=TZ)

    def start(self) -> None:
        if self.scheduler.running:
            return
        self.scheduler.add_job(
            self.run_rollover_job,
            "cron",
            hour=0,
            minute=0,
            id="daily-recommendation-rollover",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.run_daily_job,
            "cron",
            minute=15,
            id="daily-recommendation-refresh",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.run_daily_job,
            "cron",
            hour=0,
            minute="10,20,30",
            id="daily-recommendation-early-retry",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.ensure_today,
            "date",
            run_date=datetime.now(TZ) + timedelta(seconds=20),
            id="daily-recommendation-startup",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        self.scheduler.start()
        logger.info("Daily recommendation scheduler started.")

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def run_rollover_job(self) -> dict | None:
        try:
            factory = get_session_factory()
            with factory() as db:
                today = local_today()
                rollover = rollover_recommendations(db, today=today)
                removed = prune_daily_recommendations(db, today=today)
                if removed:
                    logger.info("Daily recommendation cleanup removed %d rows.", removed)
                return {"removed": removed, **rollover}
        except Exception:
            logger.warning("Daily recommendation rollover failed", exc_info=True)
        return None

    def run_daily_job(self) -> dict | None:
        try:
            factory = get_session_factory()
            with factory() as db:
                today = local_today()
                rollover_recommendations(db, today=today)
                removed = prune_daily_recommendations(db, today=today)
                if removed:
                    logger.info("Daily recommendation cleanup removed %d rows.", removed)
                return refresh_daily_recommendations(db, today=today)
        except RecommendationRefreshInProgress:
            logger.info("Daily recommendation refresh is already running.")
        except RecommendationFetchError as exc:
            logger.warning("Daily recommendation refresh failed: %s", exc)
        except Exception:
            logger.warning("Daily recommendation scheduler failed", exc_info=True)
        return None

    def ensure_today(self) -> dict | None:
        try:
            factory = get_session_factory()
            with factory() as db:
                today = local_today()
                fetched_labels = db.execute(
                    select(DailyRecommendation.labels).where(
                        DailyRecommendation.fetched_date == today,
                        DailyRecommendation.is_active.is_(True),
                    )
                ).scalars().all()
                has_today_labels = any(
                    any(label in _TODAY_LABELS for label in (labels or []))
                    for labels in fetched_labels
                )
                if has_today_labels:
                    return None
                rollover_recommendations(db, today=today)
                removed = prune_daily_recommendations(db, today=today)
                if removed:
                    logger.info("Daily recommendation cleanup removed %d rows.", removed)
                return refresh_daily_recommendations(db, today=today)
        except RecommendationRefreshInProgress:
            logger.info("Daily recommendation refresh is already running.")
        except RecommendationFetchError as exc:
            logger.warning("Daily recommendation refresh failed: %s", exc)
        except Exception:
            logger.warning("Daily recommendation scheduler failed", exc_info=True)
        return None


recommendation_scheduler = DailyRecommendationScheduler()
