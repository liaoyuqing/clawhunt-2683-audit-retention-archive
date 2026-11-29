"""Offline self check: no database, standard library only."""
import subprocess
import sys

from app import selfcheck
from app.hashing import GENESIS_HASH, canonical_json, compute_record_hash, hash_input_from_entry


def test_canonical_json_is_stable_and_sorted():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_hash_input_is_field_subset():
    entry = {
        "id": "x", "chain_id": "c", "seq": 1, "org_id": "o", "site_id": "s",
        "actor_id": "a", "action": "read", "target": "t", "payload": {"k": 1},
        "created_at": "2025-01-01T00:00:00+00:00", "prev_hash": GENESIS_HASH,
        "record_hash": "z", "extra": "ignored",
    }
    subset = hash_input_from_entry(entry)
    assert "extra" not in subset
    assert subset["seq"] == 1


def test_selfcheck_main_returns_zero(capsys):
    assert selfcheck.main() == 0
    out = capsys.readouterr().out
    assert "clean   : ok=True checked=2 mismatches=0" in out
    assert "tampered: ok=False checked=2 mismatches=1" in out
    assert "SELFCHECK OK" in out


def test_selfcheck_runs_as_module_without_database():
    # The module must import and run without any database configuration.
    result = subprocess.run(
        [sys.executable, "-m", "app.selfcheck"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "SELFCHECK OK" in result.stdout
