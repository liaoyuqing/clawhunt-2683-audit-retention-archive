"""Two-administrator retention policy change workflow."""
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.retention import (
    RetentionChangeRequest,
    RetentionConfirmation,
    RetentionPolicy,
)
from app.permissions import Permission, PermissionDenied, require_permission
from app.services.soft_delete import live


def get_policy(session, org_id: str, default_months: int = 18) -> RetentionPolicy:
    policy = session.execute(
        select(RetentionPolicy).where(
            RetentionPolicy.org_id == org_id,
            live(RetentionPolicy),
        )
    ).scalar_one_or_none()
    if policy is None:
        policy = RetentionPolicy(
            org_id=org_id,
            retention_months=default_months,
            created_at=datetime.now(tz=timezone.utc),
        )
        session.add(policy)
        session.flush()
    return policy


def request_change(session, *, role, org_id: str, new_months: int,
                   actor: str, ttl_minutes: int = 60,
                   default_months: int = 18) -> RetentionChangeRequest:
    require_permission(role, Permission.RETENTION_REQUEST)
    if new_months < 1 or new_months > 120:
        raise ValueError("retention months out of range")
    policy = get_policy(session, org_id, default_months)
    now = datetime.now(tz=timezone.utc)
    request = RetentionChangeRequest(
        org_id=org_id,
        old_months=policy.retention_months,
        new_months=new_months,
        status="pending",
        requested_by=actor,
        confirmation_token=secrets.token_hex(16),
        created_at=now,
        expires_at=now + timedelta(minutes=ttl_minutes),
    )
    session.add(request)
    session.flush()
    return request


def _load(session, request_id) -> RetentionChangeRequest:
    return session.execute(
        select(RetentionChangeRequest).where(
            RetentionChangeRequest.id == uuid.UUID(str(request_id)),
            live(RetentionChangeRequest),
        )
    ).scalar_one_or_none()


def confirm(session, *, role, request_id, admin_id: str, token: str,
            decision: str = "confirm") -> dict:
    require_permission(role, Permission.RETENTION_CONFIRM)
    request = _load(session, request_id)
    if request is None:
        raise PermissionDenied("unknown retention change request")
    now = datetime.now(tz=timezone.utc)
    if request.status != "pending":
        return {"applied": False, "status": request.status, "reason": "not pending"}
    if now > _aware(request.expires_at):
        request.status = "expired"
        session.flush()
        return {"applied": False, "status": "expired", "reason": "expired"}
    if token != request.confirmation_token:
        return {"applied": False, "status": request.status, "reason": "bad token"}
    existing = session.execute(
        select(RetentionConfirmation).where(
            RetentionConfirmation.request_id == request.id,
            RetentionConfirmation.admin_id == admin_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            RetentionConfirmation(
                request_id=request.id,
                admin_id=admin_id,
                token=token,
                decision=decision,
                created_at=now,
            )
        )
        session.flush()
    if decision != "confirm":
        request.status = "rejected"
        session.flush()
        return {"applied": False, "status": "rejected", "reason": "rejected"}
    confirmations = session.execute(
        select(RetentionConfirmation.admin_id).where(
            RetentionConfirmation.request_id == request.id,
            RetentionConfirmation.decision == "confirm",
        )
    ).scalars().all()
    distinct = sorted(set(confirmations))
    if len(distinct) < 2:
        return {"applied": False, "status": "pending",
                "reason": "need two distinct administrators",
                "confirmed_by": distinct}
    policy = get_policy(session, request.org_id)
    policy.retention_months = request.new_months
    policy.updated_at = now
    policy.updated_by = admin_id
    request.status = "applied"
    request.applied_at = now
    session.flush()
    return {"applied": True, "status": "applied", "months": request.new_months,
            "confirmed_by": distinct}


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def reject(session, *, role, request_id, admin_id: str, token: str) -> dict:
    return confirm(session, role=role, request_id=request_id, admin_id=admin_id,
                   token=token, decision="reject")
