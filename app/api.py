"""HTTP surface for audit ingestion, archiving, purge and retention changes."""
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.config import load_settings
from app.db import configure, new_session
from app.models.audit_log import AuditLog
from app.models.archive import ArchiveRecord
from app.permissions import Permission, PermissionDenied, Role, require_permission
from app.services import archive as archive_service
from app.services import hash_chain, periods, purge, retention
from app.storage import LocalObjectStorage


class AuditLogIn(BaseModel):
    chain_id: str
    org_id: str
    site_id: str
    actor_id: str
    action: str
    target: str = ""
    payload: dict = Field(default_factory=dict)


class ArchiveRunIn(BaseModel):
    org_id: str
    site_id: str
    retention_months: int | None = None


class RetentionRequestIn(BaseModel):
    org_id: str
    new_months: int


class ConfirmationIn(BaseModel):
    admin_id: str
    token: str
    decision: str = "confirm"


def _role(x_role: str = Header(default="normal")) -> Role:
    try:
        return Role(x_role)
    except ValueError:
        raise HTTPException(status_code=403, detail="unknown role")


def _session(request: Request):
    session = new_session(request.app.state.engine)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def create_app(settings=None) -> FastAPI:
    settings = settings or load_settings()
    configure(settings.database_url)
    app = FastAPI(title="audit-retention")
    app.state.settings = settings
    app.state.storage = LocalObjectStorage(settings.archive_storage_root)
    from app.db import get_engine

    app.state.engine = get_engine()

    @app.exception_handler(PermissionDenied)
    def _permission_handler(request, exc):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/audit/logs", status_code=201)
    def append_log(body: AuditLogIn, role: Role = Depends(_role), session=Depends(_session)):
        require_permission(role, Permission.AUDIT_WRITE)
        record = hash_chain.append_audit_record(
            session,
            chain_id=body.chain_id,
            org_id=body.org_id,
            site_id=body.site_id,
            actor_id=body.actor_id,
            action=body.action,
            target=body.target,
            payload=body.payload,
            created_by=body.actor_id,
        )
        return {"id": str(record.id), "seq": record.seq, "record_hash": record.record_hash,
                "prev_hash": record.prev_hash}

    @app.get("/audit/logs")
    def list_logs(chain_id: str, role: Role = Depends(_role), session=Depends(_session)):
        require_permission(role, Permission.AUDIT_READ)
        rows = session.execute(
            select(AuditLog).where(AuditLog.chain_id == chain_id).order_by(AuditLog.seq)
        ).scalars()
        return {"items": [hash_chain._record_entry(row) for row in rows]}

    @app.post("/audit/archive/run")
    def run_archive(body: ArchiveRunIn, role: Role = Depends(_role), session=Depends(_session)):
        require_permission(role, Permission.AUDIT_ARCHIVE)
        months = body.retention_months or settings.audit_retention_months
        return archive_service.run_archive_job(
            session,
            app.state.storage,
            org_id=body.org_id,
            site_id=body.site_id,
            actor=role.value,
            retention_months=months,
        )

    @app.get("/audit/archive/verify")
    def verify_archive(object_key: str, role: Role = Depends(_role)):
        require_permission(role, "audit:read")
        data = app.state.storage.get(object_key)
        return hash_chain.verify_archive_bytes(data)

    @app.delete("/audit/logs/partitions/{month}")
    def delete_partition(month: str, role: Role = Depends(_role), session=Depends(_session)):
        try:
            require_permission(role, Permission.AUDIT_PURGE)
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        year, mon = periods.parse_month_key(month)
        archive_row = session.execute(
            select(ArchiveRecord).where(ArchiveRecord.month == month)
        ).scalar_one_or_none()
        return purge.purge_month_partition(
            session, role=role, year=year, month=mon,
            require_archive=True, archive_exists=archive_row is not None,
        )

    @app.post("/retention/requests", status_code=201)
    def create_request(body: RetentionRequestIn, role: Role = Depends(_role), session=Depends(_session)):
        try:
            request = retention.request_change(
                session, role=role, org_id=body.org_id, new_months=body.new_months,
                actor=role.value, default_months=settings.audit_retention_months,
            )
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        return {"id": str(request.id), "token": request.confirmation_token,
                "old_months": request.old_months, "new_months": request.new_months}

    @app.post("/retention/requests/{request_id}/confirmations")
    def confirm(request_id: str, body: ConfirmationIn, role: Role = Depends(_role),
                session=Depends(_session)):
        try:
            return retention.confirm(
                session, role=role, request_id=request_id, admin_id=body.admin_id,
                token=body.token, decision=body.decision,
            )
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    return app