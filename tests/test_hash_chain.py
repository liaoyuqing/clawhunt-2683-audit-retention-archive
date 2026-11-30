"""AC1: hash chain construction and independent verification."""
import copy

import pytest

from app.services import hash_chain


def _entry(seq, prev_hash, payload=None):
    entry = {
        "id": "00000000-0000-0000-0000-%012d" % seq,
        "chain_id": "chain-a",
        "seq": seq,
        "org_id": "org-demo",
        "site_id": "site-demo",
        "actor_id": "user-%d" % seq,
        "action": "read",
        "target": "resource-%d" % seq,
        "payload": payload or {"n": seq},
        "created_at": "2025-01-0%dT00:00:00+00:00" % seq,
        "prev_hash": prev_hash,
        "record_hash": "",
    }
    entry["record_hash"] = hash_chain.compute_record_hash(
        prev_hash, hash_chain.hash_input_from_entry(entry)
    )
    return entry


def _chain(count=5):
    entries = []
    prev = hash_chain.GENESIS_HASH
    for seq in range(1, count + 1):
        entry = _entry(seq, prev)
        entries.append(entry)
        prev = entry["record_hash"]
    return entries


def test_genesis_hash_is_stable():
    import hashlib

    expected = hashlib.sha256(b"clawhunt-audit-genesis-v1").hexdigest()
    assert hash_chain.GENESIS_HASH == expected
    assert len(hash_chain.GENESIS_HASH) == 64


def test_canonical_json_is_order_independent():
    left = {"b": 1, "a": 2}
    right = {"a": 2, "b": 1}
    assert hash_chain.canonical_json(left) == hash_chain.canonical_json(right)


def test_chain_links_each_record_to_previous():
    entries = _chain(4)
    assert entries[0]["prev_hash"] == hash_chain.GENESIS_HASH
    for previous, current in zip(entries, entries[1:]):
        assert current["prev_hash"] == previous["record_hash"]


def test_verify_clean_chain_ok():
    report = hash_chain.verify_entries(_chain(5))
    assert report["ok"] is True
    assert report["checked"] == 5
    assert report["mismatches"] == []


def test_verify_reports_first_and_last_hash():
    entries = _chain(5)
    report = hash_chain.verify_entries(entries)
    assert report["first_hash"] == entries[0]["record_hash"]
    assert report["last_hash"] == entries[-1]["record_hash"]
    assert report["first_prev_hash"] == hash_chain.GENESIS_HASH


def test_tampered_payload_fails():
    entries = _chain(5)
    entries[2]["payload"] = {"n": 999}
    report = hash_chain.verify_entries(entries)
    assert report["ok"] is False
    assert any(item["kind"] == "record_hash" for item in report["mismatches"])


def test_tampered_hash_fails():
    entries = _chain(5)
    entries[1]["record_hash"] = "0" * 64
    report = hash_chain.verify_entries(entries)
    assert report["ok"] is False


def test_tampered_prev_hash_fails():
    entries = _chain(5)
    entries[3]["prev_hash"] = "f" * 64
    report = hash_chain.verify_entries(entries)
    assert report["ok"] is False
    assert any(item["kind"] == "prev_hash" for item in report["mismatches"])


def test_reorder_detected():
    entries = _chain(5)
    entries[1], entries[2] = entries[2], entries[1]
    report = hash_chain.verify_entries(entries)
    assert report["ok"] is False


def test_tampered_genesis_anchor_detected():
    entries = _chain(3)
    # Rewrite the genesis anchor and recompute the first record's hash so the
    # internal links still line up; only the genesis anchor check can catch it.
    entries[0]["prev_hash"] = "a" * 64
    entries[0]["record_hash"] = hash_chain.compute_record_hash(
        entries[0]["prev_hash"], hash_chain.hash_input_from_entry(entries[0])
    )
    report = hash_chain.verify_entries(entries)
    assert report["ok"] is False
    assert any(item["kind"] == "genesis" for item in report["mismatches"])


def test_empty_chain_is_ok():
    report = hash_chain.verify_entries([])
    assert report["ok"] is True
    assert report["checked"] == 0