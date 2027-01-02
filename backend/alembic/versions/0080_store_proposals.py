"""Store proposals (19, 6D): a store a phone reported that the household lacks.

``store_proposal`` holds the phone's id for the store, where it was seen, and how
the proposal ended. ``receipt_document.store_proposal_id`` ties receipts to it.
A check keeps the position only while the proposal is open.

Downgrade drops both. The receipts stay; those not yet given a store have none.

Revision ID: 0080
Revises: 0079
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None

_OPEN = "status IN ('waiting', 'ready')"


def upgrade() -> None:
    op.create_table(
        "store_proposal",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=False),
        sa.Column("client_id", UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200)),
        sa.Column("lat", sa.Numeric()),
        sa.Column("lon", sa.Numeric()),
        sa.Column("accuracy_m", sa.Numeric()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "vendor_location_id",
            UUID(as_uuid=True),
            sa.ForeignKey("vendor_location.id", ondelete="SET NULL"),
        ),
        sa.Column("decided_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("user_id", "client_id", name="uq_store_proposal_client"),
        sa.CheckConstraint(
            "status IN ('waiting', 'ready', 'accepted', 'matched', 'dismissed')",
            name="ck_store_proposal_status",
        ),
        sa.CheckConstraint("(lat IS NULL) = (lon IS NULL)", name="ck_store_proposal_position"),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180", name="ck_store_proposal_range"
        ),
        sa.CheckConstraint(
            "accuracy_m IS NULL OR (lat IS NOT NULL AND accuracy_m >= 0)",
            name="ck_store_proposal_accuracy",
        ),
        sa.CheckConstraint(f"({_OPEN}) = (decided_at IS NULL)", name="ck_store_proposal_decided"),
        sa.CheckConstraint(f"{_OPEN} OR lat IS NULL", name="ck_store_proposal_erased"),
    )
    op.create_index("ix_store_proposal_status", "store_proposal", ["status"])
    op.add_column(
        "receipt_document",
        sa.Column(
            "store_proposal_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "store_proposal.id",
                name="receipt_document_store_proposal_id_fkey",
                ondelete="SET NULL",
            ),
        ),
    )
    op.create_index("ix_receipt_document_store_proposal", "receipt_document", ["store_proposal_id"])


def downgrade() -> None:
    op.drop_index("ix_receipt_document_store_proposal", table_name="receipt_document")
    op.drop_column("receipt_document", "store_proposal_id")
    op.drop_table("store_proposal")
