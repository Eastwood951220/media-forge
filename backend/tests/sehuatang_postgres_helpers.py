"""Isolated PostgreSQL schemas in an explicitly supplied disposable database."""

import os
import uuid
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


@contextmanager
def postgres_schema():
    url = os.getenv("SEHUATANG_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Disposable PostgreSQL not configured")
    admin = create_engine(url)
    schema = "sehuatang_test_" + uuid.uuid4().hex
    scoped_url = make_url(url).update_query_dict(
        {"options": "-c search_path=" + schema}
    )
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(scoped_url)
    try:
        yield engine, sessionmaker(bind=engine), scoped_url
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def claim_in_process(url, account_id, now, barrier):
    from backend.app.modules.sehuatang.repository import AccountLeaseStore

    engine = create_engine(url)
    barrier.wait(timeout=20)
    try:
        with sessionmaker(bind=engine)() as db:
            return os.getpid(), AccountLeaseStore.acquire(db, account_id, now)
    finally:
        engine.dispose()
