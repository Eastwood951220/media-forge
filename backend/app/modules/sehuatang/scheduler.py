import logging
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from backend.app.models.sehuatang import SehuatangAccount
from shared.database.session import get_session_factory
from .credentials import CredentialCipher, CredentialUnavailable
from .repository import AccountLeaseStore, ActionRepository
from .planning_service import ensure_daily_plan
from .executor import execute_action
from .adapters.docker_chrome import DockerChromeSite

logger = logging.getLogger(__name__)


class SehuatangScheduler:
    def __init__(self):
        self.scheduler = BackgroundScheduler(timezone="UTC")
        self.pool = None
        self.futures = {}

    def start(self):
        try:
            CredentialCipher.from_environment()
        except CredentialUnavailable:
            return
        if self.scheduler.running:
            return
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sehuatang")
        self.scheduler.add_job(
            self.tick, "interval", seconds=30, max_instances=1, coalesce=True
        )
        from .catalog import tick as collect_boards
        self.scheduler.add_job(collect_boards, "interval", seconds=45, max_instances=1, coalesce=True)
        self.scheduler.start()

    def shutdown(self):
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
        self.pool = None

    def tick(self):
        try:
            cipher = CredentialCipher.from_environment()
            factory = get_session_factory()
            now = datetime.now(timezone.utc)
            self.futures = {k: v for k, v in self.futures.items() if not v.done()}
            with factory() as db:
                accounts = db.scalars(
                    select(SehuatangAccount).where(
                        SehuatangAccount.enabled.is_(True),
                        SehuatangAccount.paused.is_(False),
                    )
                ).all()
                for account in accounts:
                    token = AccountLeaseStore.acquire(db, account.id, now)
                    if not token:
                        continue
                    try:
                        ensure_daily_plan(db, account, now, random.SystemRandom())
                    finally:
                        AccountLeaseStore.release(db, account.id, token)
                if self.pool:
                    for action_id in ActionRepository.claim_due(
                        db, now, "scheduler", limit=4
                    ):
                        if len(self.futures) >= 2:
                            break
                        if action_id in self.futures:
                            continue
                        self.futures[action_id] = self.pool.submit(
                            execute_action,
                            action_id,
                            session_factory=factory,
                            site_factory=DockerChromeSite,
                            cipher=cipher,
                            clock=lambda: datetime.now(timezone.utc),
                            rng=random.SystemRandom(),
                        )
        except Exception:
            # No exception repr: network/driver exceptions can contain sensitive request bodies.
            logger.warning(
                "Sehuatang scheduler unavailable; check database and credential key"
            )


sehuatang_scheduler = SehuatangScheduler()
