"""What an ingredient is made from: 1 lime gives 30 ml of lime juice (07, 3D; #524, J1).

``ingredient`` gains ``made_from_ingredient_id`` (the fruit), ``made_from_qty`` and
``made_from_unit`` (what one of it gives) and ``made_from_confirmed``. A recipe line
on the juice that has no price of its own costs from the fruit's.

Every column starts empty, so no cost changes until a person sets one. Downgrade
drops them; run ``kerp recompute-costs`` after it, since lines costed this way
would otherwise keep their figures until the next change.

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ingredient",
        sa.Column(
            "made_from_ingredient_id",
            UUID(as_uuid=True),
            sa.ForeignKey("ingredient.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("ingredient", sa.Column("made_from_qty", sa.Numeric()))
    op.add_column(
        "ingredient",
        sa.Column("made_from_unit", sa.String(16), sa.ForeignKey("unit.code"), nullable=True),
    )
    op.add_column(
        "ingredient",
        sa.Column("made_from_confirmed", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index(
        "ix_ingredient_made_from_ingredient_id", "ingredient", ["made_from_ingredient_id"]
    )
    op.create_check_constraint(
        "ck_ingredient_made_from",
        "ingredient",
        "made_from_ingredient_id IS NULL OR (made_from_ingredient_id <> id"
        " AND made_from_qty IS NOT NULL AND made_from_qty > 0 AND made_from_unit IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_ingredient_made_from", "ingredient", type_="check")
    op.drop_index("ix_ingredient_made_from_ingredient_id", table_name="ingredient")
    op.drop_column("ingredient", "made_from_confirmed")
    op.drop_column("ingredient", "made_from_unit")
    op.drop_column("ingredient", "made_from_qty")
    op.drop_column("ingredient", "made_from_ingredient_id")
