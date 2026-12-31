"""Two purchases a person said are not the same receipt (04, 2H; #602).

``purchase_distinct_pair`` holds "Not the same receipt": the warning on a purchase in
review doesn't name that pair again. It mirrors ``product_distinct_pair`` (0038): a
decision, not a fact; the pair is stored in id order, and removing a purchase removes
its pairs.

Revision ID: 0075
Revises: 0074
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def _side(name: str) -> sa.Column:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("purchase.id", ondelete="CASCADE"),
        primary_key=True,
    )


def upgrade() -> None:
    op.create_table(
        "purchase_distinct_pair",
        _side("purchase_a"),
        _side("purchase_b"),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("app_user.id")),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("purchase_a < purchase_b", name="ck_purchase_distinct_pair_order"),
    )
    op.create_index("ix_purchase_distinct_pair_b", "purchase_distinct_pair", ["purchase_b"])


def downgrade() -> None:
    op.drop_index("ix_purchase_distinct_pair_b", table_name="purchase_distinct_pair")
    op.drop_table("purchase_distinct_pair")
