"""HTTP surface: status codes for ingestion, purge and retention flows."""
import pytest
from fastapi.testclient import TestClient

import app.identity as identity
from app.api import create_app
from app.config import Settings
from app.services import hash_chain, periods

SECRET = "unit-test-secret-value"


def _h(agent_id, role):
    return {"x-agent-token": identity.mint_token(agent_id, role, secret=SECRET)}


@pytest.fixture()
def client(database_url, engine, tmp_path):
    settings = Settings(
        database_url=database_url,
        archive_storage_root=str(tmp_path / "archive_store"),
        archive_bucket="audit-archive",
        audit_retention_months=18,
        redis_url="",
        archive_compression="gzip",
        audit_token_secret="unit-test-secret-value",
        audit_token_ttl_seconds=300,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def _log(client, headers, chain="chain-api"):
    return client.post(
        "/audit/logs",
        headers=headers,
        json={
            "chain_id": chain,
            "org_id": "org-api",
            "site_id": "site-api",
            "actor_id": "actor-1",
            "action": "read",
            "target": "t-1",
            "payload": {"k": "v"},
        },
    )


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ingest_log_returns_hashes(client):
    response = _log(client, _h("agent-normal", "normal"))
    assert response.status_code == 201
    body = response.json()
    assert len(body["record_hash"]) == 64
    assert len(body["prev_hash"]) == 64


def test_auditor_cannot_write(client):
    response = client.post(
        "/audit/logs",
        headers=_h("agent-auditor", "auditor"),
        json={"chain_id": "c", "org_id": "o", "site_id": "s", "actor_id": "a",
              "action": "read", "payload": {}},
    )
    assert response.status_code == 403


def test_missing_token_is_403(client):
    response = client.post(
        "/audit/logs",
        json={"chain_id": "c", "org_id": "o", "site_id": "s", "actor_id": "a",
              "action": "read", "payload": {}},
    )
    assert response.status_code == 403


def test_normal_role_delete_partition_is_403(client, session):
    hash_chain.append_audit_record(
        session, chain_id="chain-api", org_id="org-api", site_id="site-api",
        actor_id="a", action="read", payload={}, created_at=periods.month_start(2024, 10),
    )
    session.commit()
    response = client.delete(
        "/audit/logs/partitions/2024-10", headers=_h("agent-normal", "normal")
    )
    assert response.status_code == 403


def test_archive_job_delete_without_archive_is_403(client, session):
    hash_chain.append_audit_record(
        session, chain_id="chain-api", org_id="org-api", site_id="site-api",
        actor_id="a", action="read", payload={}, created_at=periods.month_start(2024, 9),
    )
    session.commit()
    response = client.delete(
        "/audit/logs/partitions/2024-09", headers=_h("agent-arch", "archive_job")
    )
    assert response.status_code == 403


def test_retention_request_and_single_confirmation(client):
    headers = _h("admin-alpha", "admin")
    created = client.post(
        "/retention/requests", headers=headers,
        json={"org_id": "org-api", "new_months": 12},
    )
    assert created.status_code == 201
    body = created.json()
    confirm = client.post(
        "/retention/requests/%s/confirmations" % body["id"],
        headers=headers,
        json={"admin_id": "admin-alpha", "token": body["token"]},
    )
    assert confirm.status_code == 200
    assert confirm.json()["applied"] is False


def test_normal_role_cannot_request_retention(client):
    response = client.post(
        "/retention/requests",
        headers=_h("agent-normal", "normal"),
        json={"org_id": "org-api", "new_months": 12},
    )
    assert response.status_code == 403


def test_plaintext_x_role_header_cannot_escalate(client, session):
    hash_chain.append_audit_record(
        session, chain_id="chain-api", org_id="org-api", site_id="site-api",
        actor_id="a", action="read", payload={}, created_at=periods.month_start(2024, 8),
    )
    session.commit()
    response = client.delete(
        "/audit/logs/partitions/2024-08",
        headers={"x-role": "archive_job"},
    )
    assert response.status_code == 403


def test_forged_token_cannot_escalate(client, session):
    hash_chain.append_audit_record(
        session, chain_id="chain-api", org_id="org-api", site_id="site-api",
        actor_id="a", action="read", payload={}, created_at=periods.month_start(2024, 7),
    )
    session.commit()
    response = client.delete(
        "/audit/logs/partitions/2024-07",
        headers={"x-agent-token": "agent.forged.archive_job.1700000000.deadbeef"},
    )
    assert response.status_code == 403