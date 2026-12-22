import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# Ensure project root is importable for backend.* and shared.* packages
_project_root = str(Path(__file__).resolve().parent.parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from shared.database.models.application_setting import ApplicationSetting  # noqa: F401
from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask  # noqa: F401
from backend.app.models.crawl_task import CrawlTask, CrawlTaskUrl  # noqa: F401
from backend.app.models.daily_recommendation import DailyRecommendation  # noqa: F401
from backend.app.models.recommendation_ranking import RecommendationRankingItem  # noqa: F401
from backend.app.models.recommendation_refresh_schedule import RecommendationRefreshSchedule  # noqa: F401
from backend.app.models.user import User  # noqa: F401
from shared.database.models.content import Movie, MovieMagnet, MovieFilter  # noqa: F401
from shared.database.models.base import Base
from shared.runtime_config import load_runtime_config

config = context.config
runtime_values = load_runtime_config(override=True)
database_url = runtime_values.get("DATABASE_URL")
if database_url:
    config.set_main_option("sqlalchemy.url", database_url.replace("+asyncpg", "+psycopg"))
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
