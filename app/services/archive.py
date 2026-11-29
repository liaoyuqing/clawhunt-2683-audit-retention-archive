"""Monthly archive job: hash-chain export, report, object storage, metadata."""
import json
from datetime import datetime, timezone

from sqlalchemy import select

from app.models.archive import ArchiveRecord
from app.models.audit_log import AuditLog
from app.services import hash_chain, periods, retention_policy
from app.storage import archive_object_key


def _list_months(session) -> list[str]:
    rows = session.execute(
        select(
            periods_month_expr()
        ).select_from(AuditLog).distinct()
    ).all()
    return sorted(row[0] for row in rows if row[0])


def periods_month_expr():
    from sqlalchemy import func

    return func.to_char(AuditLog.created_at, "YYYY-MM")


def archive_month(session, storage, *, org_id: str, site_id: str, month: str,
                  actor: str, retention_months: int,
                  generated_at: datetime | None = None) -> ArchiveRecord | None:
    """Archive one month and record its metadata. Returns None when empty."""
    year, mon = periods.parse_month_key(month)
    start, end = periods.month_bounds(year, mon)
    records = list(
        session.execute(
            select(AuditLog)
            .where(
                AuditLog.org_id == org_id,
                AuditLog.site_id == site_id,
                AuditLog.created_at >= start,
                AuditLog.created_at < end,
            )
            .order_by(AuditLog.chain_id, AuditLog.seq)
        ).scalars()
    )
    if not records:
        return None
    entries = [hash_chain._record_entry(record) for record in records]
    generated = (generated_at or datetime.now(tz=timezone.utc)).isoformat()
    data, bundle = hash_chain.build_archive_bytes(
        entries, org_id=org_id, site_id=site_id, month=month, generated_at=generated
    )
    key = archive_object_key(org_id, site_id, month)
    storage.put(key, data)
    report = bundle["verification"]
    archive = ArchiveRecord(
        org_id=org_id,
        site_id=site_id,
        month=month,
        object_key=key,
        first_hash=report["first_hash"] or "",
        last_hash=report["last_hash"] or "",
        first_prev_hash=report["first_prev_hash"] or "",
        record_count=len(entries),
        verification_ok=bool(report["ok"]),
        report_json=bundle,
        created_at=datetime.now(tz=timezone.utc),
        created_by=actor,
    )
    session.add(archive)
    session.flush()
    return archive


def run_archive_job(session, storage, *, org_id: str, site_id: str, actor: str,
                    retention_months: int, now: datetime | None = None) -> dict:
    """Archive every complete month outside the retention window."""
    now = now or retention_policy.utc_now()
    months = [m for m in _archived_candidates(session, org_id, site_id)
              if retention_policy.is_archivable(m, now, retention_months)]
    created = []
    for month in months:
        record = archive_month(
            session, storage, org_id=org_id, site_id=site_id, month=month,
            actor=actor, retention_months=retention_months, generated_at=now,
        )
        if record is not None:
            created.append(
                {
                    "month": month,
                    "object_key": record.object_key,
                    "record_count": record.record_count,
                    "first_hash": record.first_hash,
                    "last_hash": record.last_hash,
                    "verification_ok": record.verification_ok,
                }
            )
    return {
        "now": now.isoformat(),
        "retention_months": retention_months,
        "archived": created,
    }


def _archived_candidates(session, org_id: str, site_id: str) -> list[str]:
    rows = session.execute(
        select(periods_month_expr())
        .select_from(AuditLog)
        .where(AuditLog.org_id == org_id, AuditLog.site_id == site_id)
        .distinct()
    ).all()
    return sorted(row[0] for row in rows if row[0])


def verify_archive_object(storage, archive: ArchiveRecord) -> dict:
    """Verify a stored archive from its own bytes only."""
    data = storage.get(archive.object_key)
    result = hash_chain.verify_archive_bytes(data)
    result["object_key"] = archive.object_key
    return result


def load_archive_entries(storage, key: str) -> tuple[dict, list[dict], dict]:
    return hash_chain.read_archive_bytes(storage.get(key))


def archive_bytes_for_test(storage, key: str) -> bytes:
    return storage.get(key)
