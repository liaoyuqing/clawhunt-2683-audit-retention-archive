"""initial schema: audit_log parent partition + unified metadata tables

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-01

Creates the whole schema from scratch:

* audit_log -- the range-partitioned parent table. It uses a composite primary
  key (id, created_at) because PostgreSQL requires every partition key column to
  be part of the primary key, and two secondary indexes for chain lookups and
  per-org time queries.
* audit_archive, retention_policy, retention_change_request and
  retention_confirmation -- the metadata tables, all carrying the project's
  unified business columns (id UUID, org_id, site_id, created_at, created_by,
  updated_at, deleted_at for soft-delete).

Downgrade drops everything in the exact reverse order.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---- metadata tables ---------------------------------------------------
    op.create_table(
        "audit_archive",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=False),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("first_hash", sa.String(length=64), nullable=False),
        sa.Column("last_hash", sa.String(length=64), nullable=False),
        sa.Column("first_prev_hash", sa.String(length=64), nullable=False),
        sa.Column("record_count", sa.BigInteger(), nullable=False),
        sa.Column("verification_ok", sa.Boolean(), nullable=False,
                  server_default=sa.text("false")),
        sa.Column("report_json", postgresql.JSONB(astext_type=sa.Text()),
                  nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=False,
                  server_default=sa.text("'archive_job'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_audit_archive"),
    )

    op.create_table(
        "retention_policy",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=False,
                  server_default=sa.text("''")),
        sa.Column("retention_months", sa.Integer(), nullable=False,
                  server_default=sa.text("18")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=False,
                  server_default=sa.text("'system'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.String(length=128), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_retention_policy"),
        sa.UniqueConstraint("org_id", name="uq_retention_policy_org"),
    )

    op.create_table(
        "retention_change_request",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=False,
                  server_default=sa.text("''")),
        sa.Column("old_months", sa.Integer(), nullable=False),
        sa.Column("new_months", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False,
                  server_default=sa.text("'pending'")),
        sa.Column("requested_by", sa.String(length=128), nullable=False),
        sa.Column("confirmation_token", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=False,
                  server_default=sa.text("'system'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_retention_change_request"),
    )

    op.create_table(
        "retention_confirmation",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False,
                  server_default=sa.text("''")),
        sa.Column("site_id", sa.String(length=64), nullable=False,
                  server_default=sa.text("''")),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("admin_id", sa.String(length=128), nullable=False),
        sa.Column("token", sa.String(length=128), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False,
                  server_default=sa.text("'confirm'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=False,
                  server_default=sa.text("'system'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_retention_confirmation"),
        sa.ForeignKeyConstraint(
            ["request_id"], ["retention_change_request.id"],
            name="fk_retention_confirmation_request", ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "request_id", "admin_id", name="uq_retention_confirmation_admin",
        ),
    )

    # ---- audit_log partitioned parent -------------------------------------
    op.execute(
        "CREATE TABLE audit_log ("
        " id UUID NOT NULL,"
        " created_at TIMESTAMPTZ NOT NULL,"
        " chain_id VARCHAR(64) NOT NULL,"
        " seq BIGINT NOT NULL,"
        " org_id VARCHAR(64) NOT NULL,"
        " site_id VARCHAR(64) NOT NULL,"
        " actor_id VARCHAR(128) NOT NULL,"
        " action VARCHAR(128) NOT NULL,"
        " target VARCHAR(256) NOT NULL DEFAULT '',"
        " payload JSONB NOT NULL,"
        " prev_hash VARCHAR(64) NOT NULL,"
        " record_hash VARCHAR(64) NOT NULL,"
        " created_by VARCHAR(128) NOT NULL DEFAULT 'system',"
        " updated_at TIMESTAMPTZ NULL,"
        " deleted_at TIMESTAMPTZ NULL,"
        " CONSTRAINT pk_audit_log PRIMARY KEY (id, created_at)"
        ") PARTITION BY RANGE (created_at)"
    )
    op.execute(
        "CREATE INDEX ix_audit_log_chain_seq ON audit_log (chain_id, seq)"
    )
    op.execute(
        "CREATE INDEX ix_audit_log_org_created ON audit_log (org_id, created_at)"
    )


def downgrade() -> None:
    # Drop in the exact reverse order of creation.
    op.execute("DROP TABLE IF EXISTS audit_log CASCADE")
    op.execute("DROP TABLE IF EXISTS retention_confirmation CASCADE")
    op.execute("DROP TABLE IF EXISTS retention_change_request CASCADE")
    op.execute("DROP TABLE IF EXISTS retention_policy CASCADE")
    op.execute("DROP TABLE IF EXISTS audit_archive CASCADE")
