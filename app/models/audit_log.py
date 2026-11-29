"""Audit log record with a hash chain and monthly range partitioning."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    DateTime,
    Index,
    PrimaryKeyConstraint,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuditLog(Base):
    """One audit event.

    The table is partitioned by month on created_at so an archived month can be
    removed partition-wise instead of row by row. prev_hash links every record
    to its predecessor, and record_hash is the hash of
    prev_hash + newline + canonical(payload). The first record of a chain uses
    the fixed genesis value as prev_hash.
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        PrimaryKeyConstraint("id", "created_at", name="pk_audit_log"),
        Index("ix_audit_log_chain_seq", "chain_id", "seq"),
        Index("ix_audit_log_org_created", "org_id", "created_at"),
        {"postgresql_partition_by": "RANGE (created_at)"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, default=uuid.uuid4
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    chain_id: Mapped[str] = mapped_column(String(64), nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    org_id: Mapped[str] = mapped_column(String(64), nullable=False)
    site_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    target: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def hash_input(self) -> dict:
        """The exact payload that is canonicalised and hashed."""
        return {
            "id": str(self.id),
            "chain_id": self.chain_id,
            "seq": self.seq,
            "org_id": self.org_id,
            "site_id": self.site_id,
            "actor_id": self.actor_id,
            "action": self.action,
            "target": self.target,
            "payload": self.payload,
            "created_at": self.created_at.astimezone(timezone.utc).isoformat(),
        }