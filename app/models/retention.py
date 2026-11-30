"""Retention policy and the two-admin change workflow.

Every table carries the project's unified business columns: id (UUID), org_id,
site_id, created_at, created_by, updated_at and deleted_at. deleted_at doubles
as the soft-delete marker (NULL means live); see app/services/soft_delete.py for
the shared predicate used on read paths.
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class RetentionPolicy(Base):
    __tablename__ = "retention_policy"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    retention_months: Mapped[int] = mapped_column(Integer, nullable=False, default=18)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RetentionChangeRequest(Base):
    """A pending high-risk retention change.

    It only takes effect once two distinct administrators confirm it before the
    expiry deadline. A single confirmation, a rejection or an expired request
    leaves the active policy untouched.
    """

    __tablename__ = "retention_change_request"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[str] = mapped_column(String(64), nullable=False)
    site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    old_months: Mapped[int] = mapped_column(Integer, nullable=False)
    new_months: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    confirmation_token: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    confirmations: Mapped[list["RetentionConfirmation"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )


class RetentionConfirmation(Base):
    __tablename__ = "retention_confirmation"
    __table_args__ = (
        UniqueConstraint(
            "request_id", "admin_id", name="uq_retention_confirmation_admin"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("retention_change_request.id", ondelete="CASCADE"),
        nullable=False,
    )
    admin_id: Mapped[str] = mapped_column(String(128), nullable=False)
    token: Mapped[str] = mapped_column(String(128), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False, default="confirm")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    request: Mapped[RetentionChangeRequest] = relationship(
        back_populates="confirmations"
    )
