"""Test fixture: a throwaway PostgreSQL database and local archive storage."""
import os
import uuid
from urllib.parse import quote

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.db import configure

PG_HOST = os.environ.get("TEST_PG_HOST", "")
PG_PORT = os.environ.get("TEST_PG_PORT", "5432")
_HOSTQ = quote(PG_HOST, safe="") if PG_HOST else ""


def database_url_for(name: str) -> str:
    if not PG_HOST:
        raise RuntimeError("set TEST_PG_HOST (server host or unix socket dir) first")
    return "postgresql+psycopg://postgres@/%s?host=%s&port=%s" % (name, _HOSTQ, PG_PORT)


def _admin_engine():
    return create_engine(
        database_url_for("postgres"), isolation_level="AUTOCOMMIT", future=True
    )


@pytest.fixture(scope="session")
def database_url():
    name = "audit_test_%s" % uuid.uuid4().hex[:10]
    engine = _admin_engine()
    with engine.connect() as connection:
        connection.execute(text('CREATE DATABASE "%s"' % name))
    yield database_url_for(name)
    with engine.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :n AND pid <> pg_backend_pid()"
            ),
            {"n": name},
        )
        connection.execute(text('DROP DATABASE IF EXISTS "%s"' % name))
    engine.dispose()


@pytest.fixture(scope="session")
def engine(database_url):
    configure(database_url)
    from app.db import get_engine
    from app.migrate import run_upgrade

    eng = get_engine()
    # Build the schema through the real Alembic migration chain, not
    # Base.metadata.create_all, so tests exercise exactly what integrators get
    # from `alembic upgrade head`.
    run_upgrade(database_url)
    yield eng
    eng.dispose()


@pytest.fixture()
def session(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    db = factory()
    try:
        yield db
        db.commit()
    finally:
        db.rollback()
        db.close()


@pytest.fixture(autouse=True)
def clean_tables(engine):
    yield
    with engine.begin() as connection:
        for table in (
            "audit_log",
            "audit_archive",
            "retention_confirmation",
            "retention_change_request",
            "retention_policy",
        ):
            connection.execute(text("TRUNCATE TABLE %s CASCADE" % table))


@pytest.fixture()
def storage(tmp_path):
    from app.storage import LocalObjectStorage

    return LocalObjectStorage(tmp_path / "archive_store")

TEST_TOKEN_SECRET = "unit-test-secret-value"


@pytest.fixture(scope="session", autouse=True)
def configure_identity():
    """Bind a deterministic signing secret for the whole test session."""
    import app.identity as identity

    identity.configure(TEST_TOKEN_SECRET, 300)
    yield


def make_token(agent_id: str, role: str, *, ttl_seconds: int = 300, now: int | None = None) -> str:
    """Sign a token the same way production callers do, for header use."""
    import app.identity as identity

    return identity.mint_token(
        agent_id, role, secret=TEST_TOKEN_SECRET, ttl_seconds=ttl_seconds, now=now
    )
