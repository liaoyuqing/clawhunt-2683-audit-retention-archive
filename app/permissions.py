"""Role based access control for the audit subsystem.

Deletion of online audit data (purging archived partitions) is granted ONLY to
the archive job role. Ordinary roles can read and write audit records but can
never delete them.
"""
from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    ARCHIVE_JOB = "archive_job"
    AUDITOR = "auditor"
    NORMAL = "normal"


class Permission(str, Enum):
    AUDIT_READ = "audit.read"
    AUDIT_WRITE = "audit.write"
    AUDIT_ARCHIVE = "audit.archive"
    AUDIT_PURGE = "audit.purge"
    RETENTION_REQUEST = "retention.request"
    RETENTION_CONFIRM = "retention.confirm"


_ROLE_PERMISSIONS = {
    Role.ADMIN: {
        Permission.AUDIT_READ,
        Permission.RETENTION_REQUEST,
        Permission.RETENTION_CONFIRM,
    },
    Role.ARCHIVE_JOB: {
        Permission.AUDIT_READ,
        Permission.AUDIT_ARCHIVE,
        Permission.AUDIT_PURGE,
    },
    Role.AUDITOR: {Permission.AUDIT_READ},
    Role.NORMAL: {Permission.AUDIT_READ, Permission.AUDIT_WRITE},
}


class PermissionDenied(Exception):
    """Raised when an actor lacks the required permission (mapped to HTTP 403)."""

    def __init__(self, role=None, permission=None, message=None):
        self.role = role
        self.permission = permission
        if message is None:
            message = "role %r is not allowed to perform %r" % (role, permission)
        super().__init__(message)


def role_from_value(value) -> Role:
    if isinstance(value, Role):
        return value
    try:
        return Role(str(value))
    except ValueError as exc:
        raise PermissionDenied(value, "unknown-role") from exc


def has_permission(role, permission) -> bool:
    try:
        resolved = role_from_value(role)
    except PermissionDenied:
        return False
    try:
        wanted = Permission(permission)
    except ValueError:
        try:
            wanted = Permission[str(permission)]
        except KeyError:
            return False
    return wanted in _ROLE_PERMISSIONS[resolved]


def require_permission(role, permission) -> None:
    if not has_permission(role, permission):
        raise PermissionDenied(role, permission)


def permissions_for(role) -> set:
    return {item.value for item in _ROLE_PERMISSIONS[role_from_value(role)]}