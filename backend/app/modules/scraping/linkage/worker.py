"""Single durable workflow executor, elected with a PostgreSQL session lock."""
import logging
import threading

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.models.media_linkage import MediaLinkageJob
from backend.app.modules.scraping.linkage.service import now, recover_jobs
from backend.app.modules.scraping.linkage.stages import advance_job

logger = logging.getLogger(__name__)
LOCK_ID = 186420112


class LinkageWorker:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = None
        self._guard = threading.Lock()

    def start(self):
        with self._guard:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True, name="media-linkage")
            self._thread.start()

    def shutdown(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self):
        from shared.database.session import get_session_factory
        while not self._stop.is_set():
            try:
                with get_session_factory()() as probe:
                    engine = probe.get_bind()
                with engine.connect() as connection:
                    postgres = connection.dialect.name == "postgresql"
                    acquired = not postgres or connection.execute(
                        text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID},
                    ).scalar()
                    connection.commit()
                    if not acquired:
                        self._stop.wait(2)
                        continue
                    try:
                        with Session(bind=connection) as db:
                            recover_jobs(db)
                            while not self._stop.is_set():
                                from backend.app.modules.crawler.schedules.storage import dispatch_pending_schedule_storage
                                dispatch_pending_schedule_storage(db)
                                job = db.scalar(select(MediaLinkageJob).where(
                                    MediaLinkageJob.status == "queued",
                                    MediaLinkageJob.next_run_at <= now(),
                                ).order_by(MediaLinkageJob.next_run_at, MediaLinkageJob.created_at).limit(1))
                                if job is None:
                                    db.rollback()
                                    self._stop.wait(2)
                                else:
                                    advance_job(db, job)
                    finally:
                        connection.rollback()
                        if postgres:
                            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
                            connection.commit()
            except Exception:
                logger.exception("Media linkage executor failed; retrying database connection")
                self._stop.wait(5)


linkage_worker = LinkageWorker()
