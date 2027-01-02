"""What the server fills in on a store proposal (19, 6D).

``proposed`` is the fields with where each came from, ``receipts_read`` how many
readings of its receipts they came from. A check refuses a pin on a decided proposal, as 0080 does
for the phone's position.

Downgrade drops both; they can be worked out again while a proposal is open.

Revision ID: 0081
Revises: 0080
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0081"
down_revision = "0080"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "store_proposal",
        sa.Column("proposed", JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
    )
    op.add_column(
        "store_proposal",
        sa.Column("receipts_read", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint(
        "ck_store_proposal_pin_erased",
        "store_proposal",
        "status IN ('waiting', 'ready') OR (proposed -> 'pin') IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint("ck_store_proposal_pin_erased", "store_proposal", type_="check")
    op.drop_column("store_proposal", "receipts_read")
    op.drop_column("store_proposal", "proposed")
