"""Database engine and session helpers."""
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


_engine = None
_session_factory = None


def configure(database_url: str) -> None:
    global _engine, _session_factory
    _engine = create_engine(database_url, pool_pre_ping=True, future=True)
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)


def get_engine():
    if _engine is None:
        raise RuntimeError("database is not configured; call configure() first")
    return _engine


@contextmanager
def session_scope():
    if _session_factory is None:
        raise RuntimeError("database is not configured; call configure() first")
    session: Session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def new_session(engine=None) -> Session:
    factory = _session_factory
    if factory is None:
        raise RuntimeError("database is not configured; call configure() first")
    return factory()
