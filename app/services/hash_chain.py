"""Hash chain construction, verification and archive serialisation.

Each audit record stores prev_hash (the previous record's hash, or the fixed
genesis value) and record_hash = sha256(prev_hash + newline + canonical(payload)).
A month archive stores the month's first and last hash plus a verification
report, and can be verified from the archive file alone, without the online
database.
"""
import hashlib
import io
import json
import tarfile
import uuid
from datetime import datetime

from sqlalchemy import select, text

from app.models.audit_log import AuditLog
from app.services import periods

GENESIS_SEED = "clawhunt-audit-genesis-v1"
GENESIS_HASH = hashlib.sha256(GENESIS_SEED.encode("utf-8")).hexdigest()
ARCHIVE_FORMAT_VERSION = "audit-archive/1"
HASH_FIELDS = (
    "id",
    "chain_id",
    "seq",
    "org_id",
    "site_id",
    "actor_id",
    "action",
    "target",
    "payload",
    "created_at",
)


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_record_hash(prev_hash: str, hash_input: dict) -> str:
    material = prev_hash + "\n" + canonical_json(hash_input)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def record_hash_input(record: AuditLog) -> dict:
    return record.hash_input()


def append_audit_record(
    session,
    *,
    chain_id: str,
    org_id: str,
    site_id: str,
    actor_id: str,
    action: str,
    target: str = "",
    payload: dict | None = None,
    created_at: datetime | None = None,
    created_by: str = "system",
) -> AuditLog:
    """Append one record, extending the chain under an advisory lock."""
    created_at = created_at or datetime.now(tz=periods.timezone.utc)
    periods.ensure_month_partition(session, created_at)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:chain))"),
        {"chain": chain_id},
    )
    last = session.execute(
        select(AuditLog)
        .where(AuditLog.chain_id == chain_id)
        .order_by(AuditLog.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    seq = 1 if last is None else last.seq + 1
    prev_hash = GENESIS_HASH if last is None else last.record_hash
    record = AuditLog(
        id=uuid.uuid4(),
        chain_id=chain_id,
        seq=seq,
        org_id=org_id,
        site_id=site_id,
        actor_id=actor_id,
        action=action,
        target=target,
        payload=payload or {},
        prev_hash=prev_hash,
        record_hash="",
        created_at=created_at,
        created_by=created_by,
    )
    record.record_hash = compute_record_hash(prev_hash, record_hash_input(record))
    session.add(record)
    session.flush()
    return record


def _record_entry(record: AuditLog) -> dict:
    return {
        "id": str(record.id),
        "chain_id": record.chain_id,
        "seq": record.seq,
        "org_id": record.org_id,
        "site_id": record.site_id,
        "actor_id": record.actor_id,
        "action": record.action,
        "target": record.target,
        "payload": record.payload,
        "created_at": record.created_at.astimezone(periods.timezone.utc).isoformat(),
        "prev_hash": record.prev_hash,
        "record_hash": record.record_hash,
    }


def hash_input_from_entry(entry: dict) -> dict:
    return {field: entry[field] for field in HASH_FIELDS}


def verify_entries(entries: list[dict]) -> dict:
    """Recompute a chain from serialised entries, without the database."""
    report = {
        "ok": True,
        "checked": 0,
        "mismatches": [],
        "first_prev_hash": None,
        "first_hash": None,
        "last_hash": None,
    }
    if not entries:
        return report
    report["first_prev_hash"] = entries[0]["prev_hash"]
    report["first_hash"] = entries[0]["record_hash"]
    expected_prev = entries[0]["prev_hash"]
    for index, entry in enumerate(entries):
        recomputed = compute_record_hash(expected_prev, hash_input_from_entry(entry))
        report["checked"] = index + 1
        if entry["prev_hash"] != expected_prev:
            report["ok"] = False
            report["mismatches"].append(
                {"seq": entry.get("seq"), "kind": "prev_hash", "expected": expected_prev,
                 "actual": entry["prev_hash"]}
            )
        if recomputed != entry["record_hash"]:
            report["ok"] = False
            report["mismatches"].append(
                {"seq": entry.get("seq"), "kind": "record_hash",
                 "expected": recomputed, "actual": entry["record_hash"]}
            )
        expected_prev = entry["record_hash"]
    report["last_hash"] = entries[-1]["record_hash"]
    return report


def build_archive_bytes(entries: list[dict], *, org_id: str, site_id: str, month: str,
                        generated_at: str) -> tuple[bytes, dict]:
    """Build the compressed archive plus its verification report."""
    if not entries:
        report = {
            "ok": True, "checked": 0, "mismatches": [],
            "first_prev_hash": None, "first_hash": None, "last_hash": None,
        }
    else:
        report = verify_entries(entries)
    manifest = {
        "format_version": ARCHIVE_FORMAT_VERSION,
        "org_id": org_id,
        "site_id": site_id,
        "month": month,
        "record_count": len(entries),
        "first_prev_hash": report["first_prev_hash"],
        "first_hash": report["first_hash"],
        "last_hash": report["last_hash"],
        "generated_at": generated_at,
        "verification_ok": report["ok"],
        "integrity_algorithm": "sha256(prev_hash + newline + canonical_json(payload))",
    }
    records_text = "\n".join(canonical_json(entry) for entry in entries)
    if records_text:
        records_text += "\n"
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, payload in (
            ("manifest.json", canonical_json(manifest).encode("utf-8")),
            ("records.jsonl", records_text.encode("utf-8")),
            ("verification_report.json", json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")),
        ):
            info = tarfile.TarInfo(name=name)
            info.size = len(payload)
            info.mtime = 0
            archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue(), {"manifest": manifest, "verification": report}


def read_archive_bytes(data: bytes) -> tuple[dict, list[dict], dict]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        manifest = json.loads(archive.extractfile("manifest.json").read().decode("utf-8"))
        raw = archive.extractfile("records.jsonl").read().decode("utf-8")
        report = json.loads(
            archive.extractfile("verification_report.json").read().decode("utf-8")
        )
    entries = [json.loads(line) for line in raw.splitlines() if line.strip()]
    return manifest, entries, report


def verify_archive_bytes(data: bytes) -> dict:
    """Verify an archive using only its own bytes (no online database)."""
    manifest, entries, stored_report = read_archive_bytes(data)
    result = verify_entries(entries)
    result["manifest_first_hash"] = manifest.get("first_hash")
    result["manifest_last_hash"] = manifest.get("last_hash")
    result["record_count"] = len(entries)
    if len(entries) != manifest.get("record_count"):
        result["ok"] = False
        result["mismatches"].append(
            {"kind": "record_count", "expected": manifest.get("record_count"),
             "actual": len(entries)}
        )
    if entries and result["first_hash"] != manifest.get("first_hash"):
        result["ok"] = False
        result["mismatches"].append(
            {"kind": "first_hash", "expected": manifest.get("first_hash"),
             "actual": result["first_hash"]}
        )
    if entries and result["last_hash"] != manifest.get("last_hash"):
        result["ok"] = False
        result["mismatches"].append(
            {"kind": "last_hash", "expected": manifest.get("last_hash"),
             "actual": result["last_hash"]}
        )
    return result