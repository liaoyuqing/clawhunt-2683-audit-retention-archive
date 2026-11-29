"""AC2: two-administrator confirmation workflow."""
from datetime import datetime, timedelta, timezone

import pytest

from app.models.retention import RetentionChangeRequest
from app.permissions import PermissionDenied, Role
from app.services import retention


def _request(session, new_months=12):
    return retention.request_change(
        session, role=Role.ADMIN, org_id="org-keep", new_months=new_months,
        actor="admin-1",
    )


def _months(session):
    return retention.get_policy(session, "org-keep").retention_months


def test_default_policy_is_eighteen_months(session):
    assert _months(session) == 18


def test_single_confirmation_does_not_apply(session):
    request = _request(session)
    outcome = retention.confirm(
        session, role=Role.ADMIN, request_id=request.id, admin_id="admin-1",
        token=request.confirmation_token,
    )
    assert outcome["applied"] is False
    assert outcome["status"] == "pending"
    assert _months(session) == 18


def test_two_distinct_admins_apply(session):
    request = _request(session)
    first = retention.confirm(
        session, role=Role.ADMIN, request_id=request.id, admin_id="admin-1",
        token=request.confirmation_token,
    )
    assert first["applied"] is False
    second = retention.confirm(
        session, role=Role.ADMIN, request_id=request.id, admin_id="admin-2",
        token=request.confirmation_token,
    )
    assert second["applied"] is True
    assert _months(session) == 12


def test_same_admin_twice_does_not_count_twice(session):
    request = _request(session)
    retention.confirm(session, role=Role.ADMIN, request_id=request.id,
                      admin_id="admin-1", token=request.confirmation_token)
    again = retention.confirm(session, role=Role.ADMIN, request_id=request.id,
                              admin_id="admin-1", token=request.confirmation_token)
    assert again["applied"] is False
    assert _months(session) == 18


def test_wrong_token_does_not_count(session):
    request = _request(session)
    outcome = retention.confirm(session, role=Role.ADMIN, request_id=request.id,
                                admin_id="admin-1", token="wrong-token")
    assert outcome["applied"] is False
    assert _months(session) == 18


def test_rejection_blocks_application(session):
    request = _request(session)
    retention.confirm(session, role=Role.ADMIN, request_id=request.id,
                      admin_id="admin-1", token=request.confirmation_token)
    reject = retention.confirm(session, role=Role.ADMIN, request_id=request.id,
                               admin_id="admin-2", token=request.confirmation_token,
                               decision="reject")
    assert reject["status"] == "rejected"
    assert _months(session) == 18


def test_expired_request_does_not_apply(session):
    request = _request(session)
    request.expires_at = datetime.now(tz=timezone.utc) - timedelta(minutes=1)
    session.flush()
    outcome = retention.confirm(session, role=Role.ADMIN, request_id=request.id,
                                admin_id="admin-1", token=request.confirmation_token)
    assert outcome["applied"] is False
    assert outcome["status"] == "expired"
    assert _months(session) == 18


def test_non_admin_cannot_request(session):
    with pytest.raises(PermissionDenied):
        retention.request_change(session, role=Role.NORMAL, org_id="org-keep",
                                 new_months=12, actor="normal-1")


def test_non_admin_cannot_confirm(session):
    request = _request(session)
    with pytest.raises(PermissionDenied):
        retention.confirm(session, role=Role.AUDITOR, request_id=request.id,
                          admin_id="auditor-1", token=request.confirmation_token)


def test_out_of_range_months_rejected(session):
    with pytest.raises(ValueError):
        retention.request_change(session, role=Role.ADMIN, org_id="org-keep",
                                 new_months=0, actor="admin-1")
