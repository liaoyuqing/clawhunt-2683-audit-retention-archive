"""Partition-level purge of online audit data."""
from sqlalchemy import text

from app.permissions import Permission, PermissionDenied, require_permission
from app.services import periods


def purge_month_partition(session, *, role, year: int, month: int,
                          require_archive: bool = False,
                          archive_exists: bool = False) -> dict:
    """Delete one archived month from the online table, partition-wise.

    Only the archive job role holds the purge permission. When require_archive
    is set, the month must already have an archive record.
    """
    require_permission(role, Permission.AUDIT_PURGE)
    if require_archive and not archive_exists:
        raise PermissionDenied(message="month %04d-%02d has no archive record" % (year, month))
    name = periods.partition_name(year, month)
    dropped = periods.drop_month_partition(session.connection(), year, month)
    session.flush()
    return {"partition": name, "dropped": dropped}