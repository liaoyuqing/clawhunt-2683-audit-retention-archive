"""Shared soft-delete predicate.

Every unified business table carries a nullable `deleted_at` column. A row is
considered live when `deleted_at IS NULL`; setting it to a timestamp marks the
row deleted without physically removing the audit trail. Read paths should
compose :func:`live` into their WHERE clause (or use :func:`live_query`) so the
soft-delete rule lives in exactly one place:

    from app.services.soft_delete import live
    session.execute(select(RetentionPolicy).where(live(RetentionPolicy)))

Hard DELETE is reserved for the archive job removing already-archived online
audit_log partitions; soft delete is the norm for the metadata tables.
"""
from datetime import datetime, timezone

from sqlalchemy import Select, select

from app.db import Base


def live(model: type[Base]):
    """Return the SQL predicate `model.deleted_at IS NULL`."""
    return model.deleted_at.is_(None)


def live_query(model: type[Base]) -> Select:
    """Return `select(model)` filtered to rows that are not soft-deleted."""
    return select(model).where(live(model))


def mark_deleted(row: Base, *, when: datetime | None = None) -> None:
    """Soft-delete *row* by stamping its deleted_at column (idempotent)."""
    if getattr(row, "deleted_at", None) is None:
        row.deleted_at = when or datetime.now(tz=timezone.utc)
