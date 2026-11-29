"""Schema creation helpers (parent partitioned table plus metadata tables)."""
from sqlalchemy import text

from app import models  # noqa: F401  (registers the mappers)
from app.db import Base, get_engine


def create_schema() -> None:
    """Create every metadata table, then the audit_log parent partition table.

    The audit_log parent is created through raw SQL because its composite
    primary key and partitioning clause are easier to keep explicit.
    """
    engine = get_engine()
    Base.metadata.create_all(engine, tables=[
        bound for name, bound in Base.metadata.tables.items() if name != "audit_log"
    ])
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS audit_log ("
            " id UUID NOT NULL,"
            " created_at TIMESTAMPTZ NOT NULL,"
            " chain_id VARCHAR(64) NOT NULL,"
            " seq BIGINT NOT NULL,"
            " org_id VARCHAR(64) NOT NULL,"
            " site_id VARCHAR(64) NOT NULL,"
            " actor_id VARCHAR(128) NOT NULL,"
            " action VARCHAR(128) NOT NULL,"
            " target VARCHAR(256) NOT NULL DEFAULT '',"
            " payload JSONB NOT NULL,"
            " prev_hash VARCHAR(64) NOT NULL,"
            " record_hash VARCHAR(64) NOT NULL,"
            " created_by VARCHAR(128) NOT NULL DEFAULT 'system',"
            " updated_at TIMESTAMPTZ NULL,"
            " deleted_at TIMESTAMPTZ NULL,"
            " CONSTRAINT pk_audit_log PRIMARY KEY (id, created_at)"
            ") PARTITION BY RANGE (created_at)"
        ))
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_audit_log_chain_seq ON audit_log (chain_id, seq)"
        ))
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_audit_log_org_created ON audit_log (org_id, created_at)"
        ))


def drop_schema() -> None:
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS audit_log CASCADE"))
        for table in ("retention_confirmation", "retention_change_request",
                      "retention_policy", "audit_archive"):
            connection.execute(text("DROP TABLE IF EXISTS %s CASCADE" % table))
