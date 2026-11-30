"""Unified field conventions: updated_at and deleted_at (soft delete).

These cover the project-wide business-column contract that every metadata table
now shares: updated_at is a nullable timestamptz stamped on mutation, and
deleted_at is a nullable timestamptz soft-delete marker. A soft-deleted row is
excluded from the shared `live()` predicate used by the read paths.
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models.archive import ArchiveRecord
from app.models.retention import RetentionPolicy, RetentionChangeRequest
from app.permissions import PermissionDenied, Role
from app.services import retention
from app.services.soft_delete import live_query, mark_deleted


def test_policy_updated_at_roundtrip(session):
    policy = retention.get_policy(session, "org-upd")
    assert policy.updated_at is None
    now = datetime.now(tz=timezone.utc)
    policy.retention_months = 12
    policy.updated_at = now
    policy.updated_by = "admin-1"
    session.flush()
    reloaded = session.execute(
        select(RetentionPolicy).where(RetentionPolicy.org_id == "org-upd")
    ).scalar_one()
    assert reloaded.updated_at is not None
    assert reloaded.updated_at.tzinfo is not None
    assert reloaded.updated_by == "admin-1"


def test_soft_deleted_change_request_is_ignored(session):
    req = retention.request_change(
        session, role=Role.ADMIN, org_id="org-del", new_months=12, actor="admin-1"
    )
    assert session.execute(live_query(RetentionChangeRequest)).scalars().all()
    mark_deleted(req)
    session.flush()
    remaining = [
        row.id for row in session.execute(live_query(RetentionChangeRequest)).scalars().all()
    ]
    assert req.id not in remaining
    # The workflow now treats the soft-deleted request as unknown.
    with pytest.raises(PermissionDenied):
        retention.confirm(
            session,
            role=Role.ADMIN,
            request_id=req.id,
            admin_id="admin-2",
            token=req.confirmation_token,
        )


def test_soft_deleted_archive_record_has_timestamp(session):
    record = ArchiveRecord(
        org_id="org-arch",
        site_id="site-arch",
        month="2024-01",
        object_key="archive/org-arch/2024-01.tar.gz",
        first_hash="a" * 64,
        last_hash="b" * 64,
        first_prev_hash="c" * 64,
        record_count=1,
        verification_ok=True,
        report_json={},
        created_at=datetime.now(tz=timezone.utc),
        created_by="tester",
    )
    session.add(record)
    session.flush()
    assert record.updated_at is None
    assert record.deleted_at is None
    mark_deleted(record)
    session.flush()
    assert record.deleted_at is not None
