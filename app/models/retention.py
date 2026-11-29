"""Retention policy and the two-admin change workflow."""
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
    retention_months: Mapped[int] = mapped_column(Integer, nullable=False, default=18)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)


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
    old_months: Mapped[int] = mapped_column(Integer, nullable=False)
    new_months: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    confirmation_token: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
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
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("retention_change_request.id", ondelete="CASCADE"),
        nullable=False,
    )
    admin_id: Mapped[str] = mapped_column(String(128), nullable=False)
    token: Mapped[str] = mapped_column(String(128), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False, default="confirm")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    request: Mapped[RetentionChangeRequest] = relationship(
        back_populates="confirmations"
    )
