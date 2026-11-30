"""Schema bootstrap compatibility shim.

The authoritative schema now lives in the Alembic migration chain under
migrations/ (revision 0001_initial_schema). `create_schema()` is kept only for
legacy callers and simply runs `alembic upgrade head`, so anything still
importing it builds exactly the same schema tests and integrators get from the
real migration. New code should call app.migrate.run_upgrade directly.
"""
from sqlalchemy import text

from app import models  # noqa: F401  (registers the mappers)
from app.db import get_engine
from app.migrate import run_upgrade


def create_schema() -> None:
    """Build the schema by running the migration chain up to head."""
    run_upgrade()


def drop_schema() -> None:
    """Drop every table (used by throwaway scripts, not by the migrations)."""
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS audit_log CASCADE"))
        for table in ("retention_confirmation", "retention_change_request",
                      "retention_policy", "audit_archive"):
            connection.execute(text("DROP TABLE IF EXISTS %s CASCADE" % table))
