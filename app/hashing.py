"""Pure standard-library hash chain primitives.

This module deliberately imports nothing from SQLAlchemy or the ORM so the chain
maths can be exercised fully offline (see app/selfcheck.py). The database-facing
code in app/services/hash_chain.py re-exports these names.
"""
import hashlib
import json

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
    # Anchor the chain to the fixed genesis value. Without this the first
    # record's prev_hash would only ever be compared against itself, so a
    # rewritten genesis (with a matching recomputed record_hash) would slip
    # through undetected.
    expected_prev = GENESIS_HASH
    if entries[0]["prev_hash"] != GENESIS_HASH:
        report["ok"] = False
        report["mismatches"].append(
            {"seq": entries[0].get("seq"), "kind": "genesis",
             "expected": GENESIS_HASH, "actual": entries[0]["prev_hash"]}
        )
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
