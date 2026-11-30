"""Monthly period helpers and PostgreSQL partition management."""
import re
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.sql import quoted_name


def month_start(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=timezone.utc)


def next_month(year: int, month: int):
    if month == 12:
        return year + 1, 1
    return year, month + 1


def month_bounds(year: int, month: int):
    ny, nm = next_month(year, month)
    return month_start(year, month), month_start(ny, nm)


def month_key(value: datetime) -> str:
    return "%04d-%02d" % (value.year, value.month)


def parse_month_key(value: str):
    year, month = value.split("-")
    return int(year), int(month)


_PARTITION_NAME_RE = re.compile(r"^audit_log_[0-9]{4}[0-9]{2}$")


def partition_name(year: int, month: int) -> str:
    name = "audit_log_%04d%02d" % (year, month)
    # The name is interpolated into DDL identifiers below, so assert the exact
    # expected shape before it ever reaches a statement. Any drift (a caller
    # passing a non-int, a renamed convention) fails here instead of producing
    # a DDL statement with an unvalidated identifier.
    if not _PARTITION_NAME_RE.match(name):
        raise ValueError("unsafe partition name: %r" % (name,))
    return name


def _sql_literal(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S+00")


def create_month_partition(connection, year: int, month: int) -> str:
    """Create the monthly partition if it does not exist. Idempotent."""
    start, end = month_bounds(year, month)
    name = partition_name(year, month)
    # Quote the identifier so the DDL renders it as a delimited identifier
    # ("audit_log_YYYYMM"); combined with partition_name()'s strict shape
    # assertion this closes any identifier-injection path in CREATE.
    ident = quoted_name(name, quote=True)
    connection.execute(
        text(
            "CREATE TABLE IF NOT EXISTS %s PARTITION OF audit_log "
            "FOR VALUES FROM ('%s') TO ('%s')"
            % (ident, _sql_literal(start), _sql_literal(end))
        )
    )
    return name


def ensure_month_partition(session, value: datetime) -> str:
    return create_month_partition(session.connection(), value.year, value.month)


def drop_month_partition(connection, year: int, month: int) -> bool:
    """Detach and drop the monthly partition. Returns True when it existed."""
    name = partition_name(year, month)
    exists = connection.execute(
        text(
            "SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = :name AND n.nspname = current_schema()"
        ),
        {"name": name},
    ).first()
    if not exists:
        return False
    # Delimited identifiers via quoted_name; name already passed
    # partition_name()'s strict ^audit_log_[0-9]{4}[0-9]{2}$ assertion.
    ident = quoted_name(name, quote=True)
    connection.execute(text("ALTER TABLE audit_log DETACH PARTITION %s" % ident))
    connection.execute(text("DROP TABLE IF EXISTS %s" % ident))
    return True
