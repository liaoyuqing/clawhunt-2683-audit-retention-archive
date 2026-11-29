"""AC1 integration: archive a month, verify from bytes, detect tampering."""
import io
import json
import tarfile

from sqlalchemy import text

from app.services import archive as archive_service
from app.services import hash_chain, periods


def _seed_month(session, year, month, count=6, org="org-keep", site="site-keep"):
    records = []
    for index in range(count):
        record = hash_chain.append_audit_record(
            session,
            chain_id="chain-keep",
            org_id=org,
            site_id=site,
            actor_id="actor-%d" % index,
            action="read",
            target="res-%d" % index,
            payload={"index": index},
            created_at=periods.month_start(year, month),
        )
        records.append(record)
    session.flush()
    return records


def test_archive_month_persists_object(session, storage):
    _seed_month(session, 2024, 11)
    record = archive_service.archive_month(
        session, storage, org_id="org-keep", site_id="site-keep", month="2024-11",
        actor="archive_job", retention_months=18,
    )
    assert record is not None
    assert record.record_count == 6
    assert record.verification_ok is True
    assert storage.exists(record.object_key)


def test_archive_manifest_has_first_and_last_hash(session, storage):
    records = _seed_month(session, 2024, 11)
    record = archive_service.archive_month(
        session, storage, org_id="org-keep", site_id="site-keep", month="2024-11",
        actor="archive_job", retention_months=18,
    )
    manifest, entries, report = archive_service.load_archive_entries(storage, record.object_key)
    assert manifest["first_hash"] == records[0].record_hash
    assert manifest["last_hash"] == records[-1].record_hash
    assert manifest["first_prev_hash"] == records[0].prev_hash
    assert manifest["record_count"] == 6


def test_verify_archive_from_bytes_only_ok(session, storage):
    _seed_month(session, 2024, 11)
    record = archive_service.archive_month(
        session, storage, org_id="org-keep", site_id="site-keep", month="2024-11",
        actor="archive_job", retention_months=18,
    )
    result = archive_service.verify_archive_object(storage, record)
    assert result["ok"] is True
    assert result["record_count"] == 6


def _rewrite_archive(storage, key, mutate):
    data = storage.get(key)
    manifest, entries, report = hash_chain.read_archive_bytes(data)
    mutate(entries, manifest, report)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        parts = {
            "manifest.json": json.dumps(manifest).encode(),
            "records.jsonl": ("\n".join(json.dumps(e) for e in entries) + "\n").encode(),
            "verification_report.json": json.dumps(report).encode(),
        }
        for name, payload in parts.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    storage.put(key, buffer.getvalue())


def test_tampering_one_record_turns_verification_red(session, storage):
    _seed_month(session, 2024, 11)
    record = archive_service.archive_month(
        session, storage, org_id="org-keep", site_id="site-keep", month="2024-11",
        actor="archive_job", retention_months=18,
    )

    def mutate(entries, manifest, report):
        entries[2]["payload"] = {"index": 999}

    _rewrite_archive(storage, record.object_key, mutate)
    result = hash_chain.verify_archive_bytes(storage.get(record.object_key))
    assert result["ok"] is False


def test_archive_skips_empty_month(session, storage):
    result = archive_service.archive_month(
        session, storage, org_id="org-keep", site_id="site-keep", month="2020-01",
        actor="archive_job", retention_months=18,
    )
    assert result is None


def test_run_archive_job_archives_only_expired(session, storage):
    from datetime import datetime, timezone

    _seed_month(session, 2024, 11)  # old, outside 18 months
    _seed_month(session, 2026, 1)   # recent, inside window
    outcome = archive_service.run_archive_job(
        session, storage, org_id="org-keep", site_id="site-keep",
        actor="archive_job", retention_months=18,
        now=datetime(2026, 6, 15, tzinfo=timezone.utc),
    )
    archived_months = [item["month"] for item in outcome["archived"]]
    assert "2024-11" in archived_months
    assert "2026-01" not in archived_months
