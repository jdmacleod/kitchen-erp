"""Makers' own pages (04, 2M; #683).

``maker_site`` remembers that a site belongs to a product's maker, not to a store.
``maker_page`` is a product's page there, with the maker's price for reference. It is
apart from ``vendor_listing``, whose rows always have a vendor and feed posted prices.

Downgrade drops both. Products keep what was read from the pages.

Revision ID: 0082
Revises: 0080
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0082"
down_revision = "0080"
branch_labels = None
depends_on = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "maker_site",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("host", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("host", name="uq_maker_site_host"),
    )
    op.create_table(
        "maker_page",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("maker_name", sa.Text(), nullable=False),
        sa.Column(
            "product_id",
            UUID(as_uuid=True),
            sa.ForeignKey("product.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("price_amount", sa.Numeric(12, 4)),
        sa.Column("price_qty", sa.Numeric()),
        sa.Column("price_unit", sa.String(16), sa.ForeignKey("unit.code")),
        sa.Column("last_captured_at", sa.DateTime(timezone=True), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("canonical_url", name="uq_maker_page_url"),
        sa.CheckConstraint(
            "(price_amount IS NULL) = (price_qty IS NULL) "
            "AND (price_amount IS NULL) = (price_unit IS NULL)",
            name="ck_maker_page_price",
        ),
    )
    op.create_index("ix_maker_page_product_id", "maker_page", ["product_id"])


def downgrade() -> None:
    op.drop_table("maker_page")
    op.drop_table("maker_site")
