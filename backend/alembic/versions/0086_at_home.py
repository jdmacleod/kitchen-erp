"""What a person says is at home, and which ingredients are staples (21, 5A).

``at_home_mark`` is one tap each: an ingredient, a kitchen, *have* or *out*, and when.
The guess is worked out from these and the purchases each time it is read, and is never
stored. A mark is not changed; taking one back deletes it, so this is an ordinary
table and not one of the append-only facts.

``ingredient.staple`` is what a person said: true, false, or null where nobody has, when
the server assumes it from the recipes (6E). It holds for every kitchen.

Downgrade drops both. Nothing else records what was said.

Revision ID: 0086
Revises: 0081
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0086"
down_revision = "0081"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "at_home_mark",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "home_base_id",
            UUID(as_uuid=True),
            sa.ForeignKey("home_base.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ingredient_id",
            UUID(as_uuid=True),
            sa.ForeignKey("ingredient.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("said", sa.String(8), nullable=False),
        sa.Column("said_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("said_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=False),
        sa.CheckConstraint("said IN ('have', 'out')", name="ck_at_home_mark_said"),
    )
    # The latest mark of each ingredient in a kitchen.
    op.create_index(
        "ix_at_home_mark_kitchen_ingredient",
        "at_home_mark",
        ["home_base_id", "ingredient_id", "said_at"],
    )
    op.create_index("ix_at_home_mark_ingredient_id", "at_home_mark", ["ingredient_id"])
    op.add_column("ingredient", sa.Column("staple", sa.Boolean()))


def downgrade() -> None:
    op.drop_column("ingredient", "staple")
    op.drop_table("at_home_mark")
