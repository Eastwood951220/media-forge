"""Requires an explicitly supplied disposable PostgreSQL database, never production."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import uuid
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.models.sehuatang import SehuatangAccount
from backend.app.models.user import User
from backend.app.modules.sehuatang.repository import AccountLeaseStore
from shared.database.models.base import Base


def test_postgres_cross_process_lease():
    url = os.getenv("SEHUATANG_TEST_DATABASE_URL")
    if not url:
        pytest.skip(
            "Disposable PostgreSQL not configured; SQLite is not concurrency evidence"
        )
    engine = create_engine(url)
    factory = sessionmaker(bind=engine)
    Base.metadata.create_all(engine)
    uid = uuid.uuid4()
    aid = uuid.uuid4()
    with factory() as db:
        db.add(
            User(
                id=uid,
                username="sehuatang-test-" + str(uid),
                hashed_password="not-a-login",
            )
        )
        db.commit()
        db.add(SehuatangAccount(id=aid, owner_id=uid, name="test"))
        db.commit()
    now = datetime.now(timezone.utc)

    def claim(_):
        with factory() as db:
            return AccountLeaseStore.acquire(db, aid, now)

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            tokens = list(pool.map(claim, range(4)))
        assert sum(bool(x) for x in tokens) == 1
    finally:
        from sqlalchemy import delete
        from backend.app.models.sehuatang import SehuatangAccountLease

        with factory() as db:
            db.execute(
                delete(SehuatangAccountLease).where(
                    SehuatangAccountLease.account_id == aid
                )
            )
            db.execute(delete(SehuatangAccount).where(SehuatangAccount.id == aid))
            db.execute(delete(User).where(User.id == uid))
            db.commit()
        engine.dispose()


def test_postgres_actual_processes_share_one_account_lease():
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing
    from backend.tests.sehuatang_postgres_helpers import (
        postgres_schema,
        claim_in_process,
    )

    with postgres_schema() as (engine, factory, url):
        tables = [User.__table__] + [
            t for t in Base.metadata.tables.values() if t.name.startswith("sehuatang_")
        ]
        Base.metadata.create_all(engine, tables=tables)
        uid, aid = uuid.uuid4(), uuid.uuid4()
        with factory() as db:
            db.add(
                User(id=uid, username="process-fixture", hashed_password="fake-only")
            )
            db.commit()
            db.add(SehuatangAccount(id=aid, owner_id=uid, name="process"))
            db.commit()
        now = datetime.now(timezone.utc)
        with multiprocessing.Manager() as manager:
            barrier = manager.Barrier(4)
            with ProcessPoolExecutor(
                max_workers=4, mp_context=multiprocessing.get_context("spawn")
            ) as pool:
                futures = [
                    pool.submit(claim_in_process, url, aid, now, barrier)
                    for _ in range(4)
                ]
                results = [f.result(timeout=30) for f in futures]
        assert len({pid for pid, token in results}) == 4
        assert sum(bool(token) for pid, token in results) == 1


def test_postgres_concurrent_submission_intent_has_one_winner():
    from threading import Barrier
    from backend.tests.sehuatang_postgres_helpers import postgres_schema
    from backend.app.models.sehuatang import SehuatangAction
    from backend.app.modules.sehuatang.planning_service import ensure_daily_plan
    from backend.app.modules.sehuatang.repository import ActionRepository
    from random import Random
    from datetime import timedelta
    from sqlalchemy import select

    with postgres_schema() as (engine, factory, url):
        tables = [User.__table__] + [
            t for t in Base.metadata.tables.values() if t.name.startswith("sehuatang_")
        ]
        Base.metadata.create_all(engine, tables=tables)
        uid, aid = uuid.uuid4(), uuid.uuid4()
        now = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
        with factory() as db:
            db.add(User(id=uid, username="intent-fixture", hashed_password="fake-only"))
            db.commit()
            a = SehuatangAccount(id=aid, owner_id=uid, name="intent", enabled=True)
            db.add(a)
            db.commit()
            ensure_daily_plan(db, a, now, Random(1))
            action = db.scalar(
                select(SehuatangAction).where(SehuatangAction.account_id == aid)
            )
            token = AccountLeaseStore.acquire(db, aid, now)
            action.lease_owner = token
            action.status = "running"
            db.commit()
            action_id = action.id
        barrier = Barrier(2)

        def attempt(_):
            with factory() as db:
                barrier.wait(timeout=10)
                try:
                    ActionRepository.mark_submission_intent(db, action_id, token, now)
                    return True
                except RuntimeError:
                    return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, range(2)))
        assert sorted(results) == [False, True]
        with factory() as db:
            assert db.get(SehuatangAction, action_id).submitted_at is not None
