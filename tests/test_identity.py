"""Signed caller identity: forgery, tampering, expiry and fail-closed startup."""
import time

import pytest
from fastapi.testclient import TestClient

import app.identity as identity
from app.api import create_app
from app.config import Settings

SECRET = "unit-test-secret-value"


def make_token(agent_id, role, **kwargs):
    kwargs.setdefault("secret", SECRET)
    return identity.mint_token(agent_id, role, **kwargs)


def test_mint_and_verify_roundtrip():
    token = make_token("agent-1", "archive_job")
    agent_id, role = identity.verify_token(token)
    assert agent_id == "agent-1"
    assert role == "archive_job"


def test_forged_signature_is_rejected():
    token = make_token("agent-1", "archive_job", secret="another-secret")
    with pytest.raises(identity.IdentityError):
        identity.verify_token(token)


def test_tampered_role_segment_is_rejected():
    token = make_token("agent-1", "normal")
    parts = token.split(".")
    parts[1] = "archive_job"  # privilege escalation attempt
    forged = ".".join(parts)
    with pytest.raises(identity.IdentityError):
        identity.verify_token(forged)


def test_tampered_timestamp_is_rejected():
    token = make_token("agent-1", "admin")
    parts = token.split(".")
    parts[2] = str(int(parts[2]) + 1000)
    with pytest.raises(identity.IdentityError):
        identity.verify_token(".".join(parts))


def test_expired_token_is_rejected():
    token = make_token("agent-1", "admin", now=int(time.time()) - 10_000)
    with pytest.raises(identity.IdentityError):
        identity.verify_token(token)


def test_unknown_role_is_rejected_at_mint():
    with pytest.raises(identity.IdentityError):
        make_token("agent-1", "superuser")


def test_missing_secret_fails_closed_at_startup(tmp_path):
    settings = Settings(
        database_url="postgresql+psycopg://x@/x?host=/nonexistent",
        archive_storage_root=str(tmp_path),
        archive_bucket="audit-archive",
        audit_retention_months=18,
        redis_url="",
        archive_compression="gzip",
        audit_token_secret="",
        audit_token_ttl_seconds=300,
    )
    # Even before touching the database, a missing secret must abort creation.
    saved = identity._secret
    identity._secret = None
    try:
        import os
        old = os.environ.pop("AUDIT_TOKEN_SECRET", None)
        with pytest.raises(RuntimeError):
            create_app(settings)
        if old is not None:
            os.environ["AUDIT_TOKEN_SECRET"] = old
    finally:
        identity._secret = saved


def test_configure_rejects_empty_secret():
    saved = identity._secret
    try:
        with pytest.raises(RuntimeError):
            identity.configure("")
    finally:
        identity._secret = saved


def _client(database_url, tmp_path):
    settings = Settings(
        database_url=database_url,
        archive_storage_root=str(tmp_path / "archive_store"),
        archive_bucket="audit-archive",
        audit_retention_months=18,
        redis_url="",
        archive_compression="gzip",
        audit_token_secret=SECRET,
        audit_token_ttl_seconds=300,
    )
    return TestClient(create_app(settings))


def test_purge_without_token_is_403(database_url, engine, tmp_path):
    with _client(database_url, tmp_path) as client:
        response = client.delete("/audit/logs/partitions/2024-10")
    assert response.status_code == 403


def test_plaintext_x_role_cannot_escalate(database_url, engine, tmp_path):
    with _client(database_url, tmp_path) as client:
        response = client.delete(
            "/audit/logs/partitions/2024-10", headers={"x-role": "archive_job"}
        )
    assert response.status_code == 403


def test_valid_archive_job_token_reaches_permission_check(database_url, engine, tmp_path, session):
    from app.services import hash_chain, periods

    hash_chain.append_audit_record(
        session, chain_id="id-chain", org_id="org-id", site_id="site-id",
        actor_id="a", action="read", payload={}, created_at=periods.month_start(2024, 6),
    )
    session.commit()
    token = make_token("agent-arch", "archive_job")
    with _client(database_url, tmp_path) as client:
        response = client.delete(
            "/audit/logs/partitions/2024-06", headers={"x-agent-token": token}
        )
    # Permission passes; blocked only by the missing archive record (still 403
    # but for the archive precondition, not the identity check).
    assert response.status_code == 403
    assert "archive" in response.json()["detail"].lower()


def test_valid_admin_token_can_create_request(database_url, engine, tmp_path):
    token = make_token("admin-x", "admin")
    with _client(database_url, tmp_path) as client:
        response = client.post(
            "/retention/requests",
            headers={"x-agent-token": token},
            json={"org_id": "org-id", "new_months": 12},
        )
    assert response.status_code == 201