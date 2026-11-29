"""Offline, database-free self check of the hash chain.

Run with: python -m app.selfcheck
It uses only the standard library (imports nothing that needs SQLAlchemy or a
database), builds a two-record chain, verifies it, then tampers one record and
verifies again. Exit code 0 means the expected OK/red transition was observed.
"""
import sys

from app.hashing import GENESIS_HASH, compute_record_hash, hash_input_from_entry, verify_entries


def _make_entry(seq: int, prev: str, payload: dict) -> dict:
    entry = {
        "id": "00000000-0000-0000-0000-%012d" % seq,
        "chain_id": "selfcheck",
        "seq": seq,
        "org_id": "demo-org",
        "site_id": "demo-site",
        "actor_id": "operator-%d" % seq,
        "action": "record.read",
        "target": "case-%d" % seq,
        "payload": payload,
        "created_at": "2025-01-0%dT00:00:00+00:00" % seq,
        "prev_hash": prev,
        "record_hash": "",
    }
    entry["record_hash"] = compute_record_hash(prev, hash_input_from_entry(entry))
    return entry


def main() -> int:
    first = _make_entry(1, GENESIS_HASH, {"n": 1})
    second = _make_entry(2, first["record_hash"], {"n": 2})
    entries = [first, second]

    clean = verify_entries(entries)
    print("clean   : ok=%s checked=%d mismatches=%d"
          % (clean["ok"], clean["checked"], len(clean["mismatches"])))

    entries[1]["payload"] = {"n": 999}
    tampered = verify_entries(entries)
    print("tampered: ok=%s checked=%d mismatches=%d"
          % (tampered["ok"], tampered["checked"], len(tampered["mismatches"])))

    ok = (clean["ok"] is True and clean["checked"] == 2 and len(clean["mismatches"]) == 0
          and tampered["ok"] is False and len(tampered["mismatches"]) == 1)
    print("SELFCHECK", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())