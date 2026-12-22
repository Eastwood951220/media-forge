from __future__ import annotations

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.models.recommendation_ranking import RecommendationRankingItem
from backend.app.modules.content.daily_recommendations.refresh_schedules import (
    REFRESH_SCHEDULE_TABS,
    ensure_refresh_schedules,
    get_refresh_schedule,
    record_refresh_result,
)
from backend.app.modules.content.daily_recommendations.service import (
    RANKING_CATEGORIES,
    RANKING_PERIODS,
    RecommendationFetchError,
    RecommendationRefreshInProgress,
    TZ,
    local_today,
    prune_daily_recommendations,
    refresh_daily_recommendations,
    refresh_ranking_recommendations,
    rollover_recommendations,
)
from shared.database.session import get_session_factory

logger = logging.getLogger(__name__)

_TODAY_LABELS = {"today_new", "today_first"}
_REFRESH_JOB_PREFIX = "recommendation-refresh:"
_STARTUP_JOB_ID = "daily-recommendation-startup"


def build_refresh_trigger(
    schedule_type: str,
    time_of_day: str,
    weekdays: list[int] | None = None,
) -> CronTrigger:
    hour, minute = [int(part) for part in time_of_day.split(":", 1)]
    kwargs: dict = {"hour": hour, "minute": minute, "timezone": TZ}
    if schedule_type == "weekly":
        kwargs["day_of_week"] = ",".join(str(day) for day in sorted(set(weekdays or [])))
    return CronTrigger(**kwargs)


class DailyRecommendationScheduler:
    """Run per-tab recommendation refresh schedules and daily retention cleanup."""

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
        self.scheduler.start()
        self.configure()
        logger.info("Daily recommendation scheduler started.")

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def configure(self) -> None:
        """Reload configurable per-tab refresh jobs from the database."""
        if not self.scheduler.running:
            return
        try:
            for job in list(self.scheduler.get_jobs()):
                job_id = str(
                    job.get("id", "") if isinstance(job, dict) else getattr(job, "id", "")
                )
                if job_id.startswith(_REFRESH_JOB_PREFIX) or job_id == _STARTUP_JOB_ID:
                    self.scheduler.remove_job(job_id)

            factory = get_session_factory()
            with factory() as db:
                schedules = ensure_refresh_schedules(db)
                schedule_rows = {row.tab: row for row in schedules}

            enabled_tabs: list[str] = []
            for tab in REFRESH_SCHEDULE_TABS:
                row = schedule_rows.get(tab)
                if row is None or not row.enabled:
                    continue
                self.scheduler.add_job(
                    self.run_tab_job,
                    build_refresh_trigger(
                        row.schedule_type,
                        row.time_of_day,
                        row.weekdays,
                    ),
                    args=[tab],
                    id=f"{_REFRESH_JOB_PREFIX}{tab}",
                    max_instances=1,
                    coalesce=True,
                    misfire_grace_time=3600,
                    replace_existing=True,
                )
                enabled_tabs.append(tab)

            daily_row = schedule_rows.get("daily")
            if (
                daily_row is not None
                and daily_row.enabled
                and daily_row.schedule_type == "daily"
            ):
                self.scheduler.add_job(
                    self.ensure_today,
                    "date",
                    run_date=datetime.now(TZ) + timedelta(seconds=20),
                    id=_STARTUP_JOB_ID,
                    max_instances=1,
                    coalesce=True,
                    replace_existing=True,
                )
            logger.info("Recommendation refresh schedules configured: %s", enabled_tabs)
        except Exception:
            logger.warning("Recommendation refresh schedule configuration failed", exc_info=True)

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

    @staticmethod
    def _execute_daily_refresh(db) -> dict | None:
        today = local_today()
        rollover_recommendations(db, today=today)
        removed = prune_daily_recommendations(db, today=today)
        if removed:
            logger.info("Daily recommendation cleanup removed %d rows.", removed)
        return refresh_daily_recommendations(db, today=today)

    def run_daily_job(self) -> dict | None:
        try:
            factory = get_session_factory()
            with factory() as db:
                return self._execute_daily_refresh(db)
        except RecommendationRefreshInProgress:
            logger.info("Daily recommendation refresh is already running.")
        except RecommendationFetchError as exc:
            logger.warning("Daily recommendation refresh failed: %s", exc)
        except Exception:
            logger.warning("Daily recommendation scheduler failed", exc_info=True)
        return None

    @staticmethod
    def _ranking_refresh_requests(db, tab: str) -> list[dict]:
        if tab == "playback":
            return [{"tab": "playback", "period": period} for period in RANKING_PERIODS]
        if tab == "ranking":
            return [
                {"tab": "ranking", "category": category, "period": period}
                for category in RANKING_CATEGORIES
                for period in RANKING_PERIODS
            ]
        if tab == "top250":
            requests: list[dict] = [{"tab": "top250"}]
            seen_years: set[int] = set()
            filter_keys = db.scalars(
                select(RecommendationRankingItem.filter_key).where(
                    RecommendationRankingItem.tab == "top250"
                )
            ).all()
            for filter_key in filter_keys:
                if not isinstance(filter_key, str) or not filter_key.startswith("year:"):
                    continue
                try:
                    year = int(filter_key.split(":", 1)[1])
                except (TypeError, ValueError):
                    continue
                if year in seen_years:
                    continue
                seen_years.add(year)
                requests.append({"tab": "top250", "year": year})
            return requests
        raise ValueError(f"不支持的刷新页面: {tab}")

    def run_tab_job(self, tab: str) -> dict | None:
        """Refresh one configured tab and persist its last-run result."""
        try:
            factory = get_session_factory()
            with factory() as db:
                schedule = get_refresh_schedule(db, tab)
                if not schedule.enabled:
                    return None

                if tab == "daily":
                    try:
                        result = self._execute_daily_refresh(db)
                        status = "success"
                        message = (
                            f"刷新 {int(result.get('count', 0))} 条，"
                            f"共抓取 {int(result.get('pages_fetched', 0))} 页"
                        )
                    except RecommendationRefreshInProgress as exc:
                        result = None
                        status = "skipped"
                        message = str(exc)
                    except RecommendationFetchError as exc:
                        result = None
                        status = "failed"
                        message = str(exc)
                    except Exception as exc:
                        db.rollback()
                        logger.warning("Daily recommendation tab refresh failed", exc_info=True)
                        result = None
                        status = "failed"
                        message = str(exc)
                else:
                    requests = self._ranking_refresh_requests(db, tab)
                    succeeded = 0
                    failed = 0
                    errors: list[str] = []
                    last_result = None
                    for request in requests:
                        try:
                            last_result = refresh_ranking_recommendations(
                                db,
                                **request,
                                wait_for_lock=True,
                                wait_seconds=30,
                            )
                            succeeded += 1
                        except (RecommendationRefreshInProgress, RecommendationFetchError) as exc:
                            failed += 1
                            errors.append(str(exc))
                        except Exception as exc:
                            db.rollback()
                            failed += 1
                            errors.append(str(exc))
                    if failed == 0:
                        status = "success"
                    elif succeeded > 0:
                        status = "partial"
                    else:
                        status = "failed"
                    message = f"成功 {succeeded} 项，失败 {failed} 项"
                    if errors:
                        message = f"{message}；{errors[0]}"
                    result = {
                        "succeeded": succeeded,
                        "failed": failed,
                        "errors": errors,
                        "last_result": last_result,
                    }

                record_refresh_result(
                    db,
                    tab,
                    status=status,
                    message=message,
                    run_at=datetime.now(TZ),
                )
                return result
        except Exception:
            logger.warning("Recommendation refresh job failed for tab=%s", tab, exc_info=True)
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
