"""AC3: only the archive job role may delete online audit data."""
import pytest

from app.permissions import (
    Permission,
    PermissionDenied,
    Role,
    has_permission,
    require_permission,
)


def test_normal_role_can_read_and_write():
    assert has_permission(Role.NORMAL, Permission.AUDIT_READ)
    assert has_permission(Role.NORMAL, Permission.AUDIT_WRITE)


def test_normal_role_cannot_purge():
    assert not has_permission(Role.NORMAL, Permission.AUDIT_PURGE)
    with pytest.raises(PermissionDenied):
        require_permission(Role.NORMAL, Permission.AUDIT_PURGE)


def test_auditor_is_read_only():
    assert has_permission(Role.AUDITOR, Permission.AUDIT_READ)
    assert not has_permission(Role.AUDITOR, Permission.AUDIT_WRITE)
    assert not has_permission(Role.AUDITOR, Permission.AUDIT_PURGE)


def test_admin_cannot_purge_either():
    assert not has_permission(Role.ADMIN, Permission.AUDIT_PURGE)
    with pytest.raises(PermissionDenied):
        require_permission(Role.ADMIN, Permission.AUDIT_PURGE)


def test_archive_job_can_purge_and_archive():
    assert has_permission(Role.ARCHIVE_JOB, Permission.AUDIT_PURGE)
    assert has_permission(Role.ARCHIVE_JOB, Permission.AUDIT_ARCHIVE)
    require_permission(Role.ARCHIVE_JOB, Permission.AUDIT_PURGE)


def test_only_archive_job_holds_purge():
    holders = [role for role in Role if has_permission(role, Permission.AUDIT_PURGE)]
    assert holders == [Role.ARCHIVE_JOB]


def test_unknown_role_is_denied():
    assert not has_permission("intruder", Permission.AUDIT_READ)
    with pytest.raises(PermissionDenied):
        require_permission("intruder", Permission.AUDIT_READ)


def test_missing_role_is_denied():
    assert not has_permission(None, Permission.AUDIT_PURGE)
    with pytest.raises(PermissionDenied):
        require_permission(None, Permission.AUDIT_PURGE)


def test_admin_holds_retention_confirm():
    assert has_permission(Role.ADMIN, Permission.RETENTION_CONFIRM)
    assert not has_permission(Role.NORMAL, Permission.RETENTION_CONFIRM)
