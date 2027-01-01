"""Receipt store hint (19, 6A): the store a phone filed a receipt under.

``capture_location_id`` is the location and ``capture_location_source`` how it was
chosen: ``nearby`` is the phone's guess, ``person`` was chosen or confirmed. Both
are null for a receipt uploaded any other way, including every one there is now.

Downgrade drops the two columns. Receipts already read keep the store they were
given; one still waiting is matched without its hint.

Revision ID: 0078
Revises: 0077
Create Date: 2027-01-01
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "receipt_document",
        sa.Column(
            "capture_location_id",
            UUID(as_uuid=True),
            sa.ForeignKey(
                "vendor_location.id",
                name="receipt_document_capture_location_id_fkey",
                ondelete="SET NULL",
            ),
        ),
    )
    op.add_column("receipt_document", sa.Column("capture_location_source", sa.String(8)))
    op.create_check_constraint(
        "ck_receipt_capture_source",
        "receipt_document",
        "capture_location_source IS NULL OR capture_location_source IN ('nearby', 'person')",
    )
    op.create_check_constraint(
        "ck_receipt_capture_pair",
        "receipt_document",
        "capture_location_id IS NULL OR capture_location_source IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint("ck_receipt_capture_pair", "receipt_document", type_="check")
    op.drop_constraint("ck_receipt_capture_source", "receipt_document", type_="check")
    op.drop_column("receipt_document", "capture_location_source")
    op.drop_column("receipt_document", "capture_location_id")
