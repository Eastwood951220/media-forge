from shared.database.models.application_setting import ApplicationSetting
"""Backend SQLAlchemy models."""

from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
from backend.app.models.crawl_task import CrawlTask, CrawlTaskUrl
from backend.app.models.crawler_agent import (
    CrawlerAgent,
    CrawlerAgentEvent,
    CrawlerAgentSession,
    CrawlerAgentWorkItem,
)
from backend.app.models.crawler_schedule import (
    CrawlerSchedule,
    CrawlerScheduleRun,
    CrawlerScheduleRunCrawlRun,
    CrawlerScheduleTask,
)
from backend.app.models.scraping_task import ScrapingTask, ScrapingTaskItem
from backend.app.models.storage_task import StorageMainTask, StorageSubTask
from backend.app.models.user import User
from backend.app.models.jellyfin_sync import JellyfinSyncState
from backend.app.models.media_linkage import MediaLinkageJob
from backend.app.models.daily_recommendation import DailyRecommendation
from backend.app.models.recommendation_ranking import RecommendationRankingItem
from backend.app.models.recommendation_refresh_schedule import RecommendationRefreshSchedule

__all__ = [
    "User",
    "CrawlTask",
    "CrawlTaskUrl",
    "CrawlRun",
    "CrawlRunDetailTask",
    "CrawlerAgent",
    "CrawlerAgentEvent",
    "CrawlerAgentSession",
    "CrawlerAgentWorkItem",
    "CrawlerSchedule",
    "CrawlerScheduleTask",
    "CrawlerScheduleRun",
    "CrawlerScheduleRunCrawlRun",
    "StorageMainTask",
    "StorageSubTask",
    "ScrapingTask",
    "ScrapingTaskItem",
    "JellyfinSyncState",
    "MediaLinkageJob",
    "DailyRecommendation",
    "RecommendationRankingItem",
    "RecommendationRefreshSchedule",
]

from backend.app.models.sehuatang import SehuatangAccount, SehuatangDailyPlan, SehuatangAction, SehuatangAccountLease
from backend.app.models.sehuatang import SehuatangWeeklyPlan

__all__ += ["SehuatangAccount", "SehuatangDailyPlan", "SehuatangAction", "SehuatangAccountLease", "SehuatangWeeklyPlan"]
