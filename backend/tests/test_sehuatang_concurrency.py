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
