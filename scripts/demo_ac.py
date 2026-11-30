"""End-to-end evidence run for the three acceptance criteria.

Runs against a real PostgreSQL instance using only fictional data and prints
the observed numbers. Configure DEMO_PG_HOST / DEMO_PG_PORT first.
"""
import io
import json
import os
import sys
import tarfile
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.db import configure
from app.migrate import run_upgrade
from app.permissions import PermissionDenied, Role
from app.services import archive as archive_service
from app.services import hash_chain, periods, purge, retention
from app.storage import LocalObjectStorage


def fresh_database():
    host = os.environ.get("DEMO_PG_HOST", "")
    port = os.environ.get("DEMO_PG_PORT", "5432")
    if not host:
        raise SystemExit("set DEMO_PG_HOST / DEMO_PG_PORT first")
    base = "postgresql+psycopg://postgres@/postgres?host=%s&port=%s" % (host, port)
    name = "audit_demo_%s" % uuid.uuid4().hex[:8]
    admin = create_engine(base, isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(text('CREATE DATABASE "%s"' % name))
    url = "postgresql+psycopg://postgres@/%s?host=%s&port=%s" % (name, host, port)
    return admin, name, url


def seed(session, year, month, count):
    for index in range(count):
        hash_chain.append_audit_record(
            session,
            chain_id="demo-chain",
            org_id="demo-org",
            site_id="demo-site",
            actor_id="operator-%d" % index,
            action="record.read",
            target="case-%d" % index,
            payload={"case": index, "note": "fictional"},
            created_at=periods.month_start(year, month),
        )
    session.flush()


def rewrite(storage, key, mutate):
    manifest, entries, report = hash_chain.read_archive_bytes(storage.get(key))
    mutate(entries)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        payloads = {
            "manifest.json": json.dumps(manifest).encode(),
            "records.jsonl": ("\n".join(json.dumps(e) for e in entries) + "\n").encode(),
            "verification_report.json": json.dumps(report).encode(),
        }
        for label, body in payloads.items():
            info = tarfile.TarInfo(label)
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    storage.put(key, buffer.getvalue())


def main():
    admin, name, url = fresh_database()
    configure(url)
    from app.db import get_engine

    engine = get_engine()
    # Build the schema through the real Alembic migration chain.
    run_upgrade(url)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    session = factory()
    store_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".demo-store")
    storage = LocalObjectStorage(store_dir)

    print("=== AC1 hash chain + independent archive verification ===")
    seed(session, 2024, 11, 8)
    record = archive_service.archive_month(
        session, storage, org_id="demo-org", site_id="demo-site", month="2024-11",
        actor="archive_job", retention_months=18,
    )
    print("archive object key      :", record.object_key)
    print("records archived        :", record.record_count)
    print("first hash (manifest)   :", record.first_hash)
    print("last hash  (manifest)   :", record.last_hash)
    print("first prev hash         :", record.first_prev_hash)
    clean = archive_service.verify_archive_object(storage, record)
    print("verify from bytes alone :", "OK" if clean["ok"] else "FAILED",
          "checked=%d mismatches=%d" % (clean["checked"], len(clean["mismatches"])))

    rewrite(
        storage,
        record.object_key,
        lambda entries: entries[3].__setitem__("payload", {"case": 3, "note": "tampered"}),
    )
    dirty = hash_chain.verify_archive_bytes(storage.get(record.object_key))
    print("verify after tampering  :", "OK" if dirty["ok"] else "RED",
          "checked=%d mismatches=%d" % (dirty["checked"], len(dirty["mismatches"])))
    print("first mismatch detail   :", json.dumps(dirty["mismatches"][:1], ensure_ascii=False))

    print()
    print("=== AC2 two-administrator confirmation ===")
    policy = retention.get_policy(session, "demo-org")
    print("policy before           :", policy.retention_months, "months")
    request = retention.request_change(
        session, role=Role.ADMIN, org_id="demo-org", new_months=12, actor="admin-alpha"
    )
    first = retention.confirm(
        session, role=Role.ADMIN, request_id=request.id, admin_id="admin-alpha",
        token=request.confirmation_token,
    )
    print("after 1st confirmation  : applied=%s status=%s policy=%d" % (
        first["applied"], first["status"],
        retention.get_policy(session, "demo-org").retention_months,
    ))
    second = retention.confirm(
        session, role=Role.ADMIN, request_id=request.id, admin_id="admin-beta",
        token=request.confirmation_token,
    )
    print("after 2nd confirmation  : applied=%s status=%s policy=%d" % (
        second["applied"], second["status"],
        retention.get_policy(session, "demo-org").retention_months,
    ))

    print()
    print("=== AC3 partition purge permissions ===")
    denied = "denied"
    try:
        purge.purge_month_partition(
            session, role=Role.NORMAL, year=2024, month=11,
            require_archive=True, archive_exists=True,
        )
        denied = "ALLOWED (unexpected)"
    except PermissionDenied:
        denied = "403 PermissionDenied"
    print("normal role purge       :", denied)
    result = purge.purge_month_partition(
        session, role=Role.ARCHIVE_JOB, year=2024, month=11,
        require_archive=True, archive_exists=True,
    )
    print("archive_job purge        : dropped=%s partition=%s" % (
        result["dropped"], result["partition"]))
    remaining = session.execute(text("SELECT count(*) FROM audit_log")).scalar()
    print("online rows after purge :", remaining)

    session.rollback()
    session.close()
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :n AND pid <> pg_backend_pid()"
            ),
            {"n": name},
        )
        connection.execute(text('DROP DATABASE IF EXISTS "%s"' % name))
    admin.dispose()
    print()
    print("demo finished")


if __name__ == "__main__":
    main()
