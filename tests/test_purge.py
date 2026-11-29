"""AC3 integration: partition purge permission and archive precondition."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.permissions import PermissionDenied, Role
from app.services import archive as archive_service
from app.services import hash_chain, periods, purge


def _seed(session, year, month):
    for index in range(3):
        hash_chain.append_audit_record(
            session,
            chain_id="chain-purge",
            org_id="org-purge",
            site_id="site-purge",
            actor_id="actor",
            action="read",
            payload={"i": index},
            created_at=periods.month_start(year, month),
        )
    session.flush()


def _count(session):
    return session.execute(text("SELECT count(*) FROM audit_log")).scalar()


def test_normal_role_purge_is_denied(session, storage):
    _seed(session, 2024, 10)
    archive_service.archive_month(
        session, storage, org_id="org-purge", site_id="site-purge", month="2024-10",
        actor="archive_job", retention_months=18,
    )
    with pytest.raises(PermissionDenied):
        purge.purge_month_partition(
            session, role=Role.NORMAL, year=2024, month=10,
            require_archive=True, archive_exists=True,
        )
    assert _count(session) == 3


def test_archive_job_purge_succeeds(session, storage):
    _seed(session, 2024, 10)
    archive_service.archive_month(
        session, storage, org_id="org-purge", site_id="site-purge", month="2024-10",
        actor="archive_job", retention_months=18,
    )
    result = purge.purge_month_partition(
        session, role=Role.ARCHIVE_JOB, year=2024, month=10,
        require_archive=True, archive_exists=True,
    )
    assert result["dropped"] is True
    assert _count(session) == 0


def test_archive_job_purge_requires_archive_record(session, storage):
    _seed(session, 2024, 10)
    with pytest.raises(PermissionDenied):
        purge.purge_month_partition(
            session, role=Role.ARCHIVE_JOB, year=2024, month=10,
            require_archive=True, archive_exists=False,
        )
    assert _count(session) == 3


def test_drop_missing_partition_returns_false(session):
    result = purge.purge_month_partition(
        session, role=Role.ARCHIVE_JOB, year=2019, month=1,
        require_archive=False,
    )
    assert result["dropped"] is False
