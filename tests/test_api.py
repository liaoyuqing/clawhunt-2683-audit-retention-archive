"""HTTP surface: status codes for ingestion, purge and retention flows."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import create_app
from app.config import Settings
from app.services import hash_chain, periods


@pytest.fixture()
def client(database_url, engine, tmp_path):
    settings = Settings(
        database_url=database_url,
        archive_storage_root=str(tmp_path / "archive_store"),
        archive_bucket="audit-archive",
        audit_retention_months=18,
        redis_url="redis://example.invalid/0",
        archive_compression="gzip",
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def _log(client, chain="chain-api"):
    response = client.post(
        "/audit/logs",
        headers={"x-role": "normal"},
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
    return response


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ingest_log_returns_hashes(client):
    response = _log(client)
    assert response.status_code == 201
    body = response.json()
    assert len(body["record_hash"]) == 64
    assert len(body["prev_hash"]) == 64


def test_auditor_cannot_write(client):
    response = client.post(
        "/audit/logs",
        headers={"x-role": "auditor"},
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
    response = client.delete("/audit/logs/partitions/2024-10", headers={"x-role": "normal"})
    assert response.status_code == 403


def test_archive_job_delete_without_archive_is_403(client, session):
    hash_chain.append_audit_record(
        session, chain_id="chain-api", org_id="org-api", site_id="site-api",
        actor_id="a", action="read", payload={}, created_at=periods.month_start(2024, 9),
    )
    session.commit()
    response = client.delete("/audit/logs/partitions/2024-09", headers={"x-role": "archive_job"})
    assert response.status_code == 403


def test_retention_request_and_single_confirmation(client):
    created = client.post(
        "/retention/requests",
        headers={"x-role": "admin"},
        json={"org_id": "org-api", "new_months": 12},
    )
    assert created.status_code == 201
    body = created.json()
    confirm = client.post(
        "/retention/requests/%s/confirmations" % body["id"],
        headers={"x-role": "admin"},
        json={"admin_id": "admin-1", "token": body["token"]},
    )
    assert confirm.status_code == 200
    assert confirm.json()["applied"] is False


def test_normal_role_cannot_request_retention(client):
    response = client.post(
        "/retention/requests",
        headers={"x-role": "normal"},
        json={"org_id": "org-api", "new_months": 12},
    )
    assert response.status_code == 403
