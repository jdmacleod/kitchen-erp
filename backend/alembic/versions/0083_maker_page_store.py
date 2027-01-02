"""Where a product clipped from its maker's page is bought (04, 2M; #683).

``maker_page.bought_at_vendor_id`` names the store, or nothing. It holds no price.

Downgrade drops the column.

Revision ID: 0083
Revises: 0082
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "maker_page",
        sa.Column(
            "bought_at_vendor_id",
            UUID(as_uuid=True),
            sa.ForeignKey("vendor.id", ondelete="SET NULL"),
        ),
    )


def downgrade() -> None:
    op.drop_column("maker_page", "bought_at_vendor_id")
