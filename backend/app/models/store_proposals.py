"""Stores a phone reported that the household does not have yet (19, 6D)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, UUIDPrimaryKey

# Waiting for a receipt to be read, ready for a person, then how it ended.
PROPOSAL_OPEN = ("waiting", "ready")
PROPOSAL_DECIDED = ("accepted", "matched", "dismissed")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class StoreProposal(UUIDPrimaryKey, Timestamped, Base):
    """One new store, however many receipts name it. Never a vendor or a location:
    only a person's accept writes those (non-negotiable 8)."""

    __tablename__ = "store_proposal"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_store_proposal_client"),
        CheckConstraint(
            _in("status", PROPOSAL_OPEN + PROPOSAL_DECIDED), name="ck_store_proposal_status"
        ),
        CheckConstraint("(lat IS NULL) = (lon IS NULL)", name="ck_store_proposal_position"),
        CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180", name="ck_store_proposal_range"
        ),
        CheckConstraint(
            "accuracy_m IS NULL OR (lat IS NOT NULL AND accuracy_m >= 0)",
            name="ck_store_proposal_accuracy",
        ),
        CheckConstraint(
            f"({_in('status', PROPOSAL_OPEN)}) = (decided_at IS NULL)",
            name="ck_store_proposal_decided",
        ),
        # Where the person stood is not kept once it has served its purpose.
        CheckConstraint(
            f"{_in('status', PROPOSAL_OPEN)} OR lat IS NULL", name="ck_store_proposal_erased"
        ),
        CheckConstraint(
            f"{_in('status', PROPOSAL_OPEN)} OR (proposed -> 'pin') IS NULL",
            name="ck_store_proposal_pin_erased",
        ),
        Index("ix_store_proposal_status", "status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    # The id the phone made, which ties its receipts and retries to one proposal.
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200))
    lat: Mapped[Decimal | None] = mapped_column(Numeric)
    lon: Mapped[Decimal | None] = mapped_column(Numeric)
    accuracy_m: Mapped[Decimal | None] = mapped_column(Numeric)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="waiting")
    # What the server worked out, as {field: {"value", "source"}} (store_filling).
    proposed: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # How many readings of its receipts that came from, so another one is noticed.
    receipts_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The store it turned out to be, when accepted or matched.
    vendor_location_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vendor_location.id", ondelete="SET NULL")
    )
    # Null when it closed by itself, because its receipts got a store by hand.
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
