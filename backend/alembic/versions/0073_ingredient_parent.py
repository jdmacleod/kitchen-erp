"""An ingredient can be a kind of another: bourbon is a kind of whiskey (07, 3D; #525).

``ingredient`` gains ``parent_id``. A recipe line on the parent that no product of its
own prices takes a price from its kinds' products. One level only, which the service
keeps; the database refuses an ingredient that is its own parent.

The column starts empty, so no cost changes until a person sets one. Downgrade drops
it; run ``kerp recompute-costs`` after it, since lines priced this way would otherwise
keep their figures until the next change.

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ingredient",
        sa.Column(
            "parent_id",
            UUID(as_uuid=True),
            sa.ForeignKey("ingredient.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_ingredient_parent_id", "ingredient", ["parent_id"])
    op.create_check_constraint(
        "ck_ingredient_parent_not_itself", "ingredient", "parent_id IS NULL OR parent_id <> id"
    )


def downgrade() -> None:
    op.drop_constraint("ck_ingredient_parent_not_itself", "ingredient", type_="check")
    op.drop_index("ix_ingredient_parent_id", table_name="ingredient")
    op.drop_column("ingredient", "parent_id")
