"""Dinner this week: picks, and when a recipe was cooked (22, 5B).

``dinner_pick`` is a recipe someone picked for a kitchen. One is open at a time for a
recipe and kitchen (a partial unique index), so two people picking it make one pick
(5B.5). It ends when the recipe is cooked or the pick is taken off; an open one older
than two weeks is no longer shown.

``recipe_cooked`` is a recipe cooked in a kitchen on a day, once however often it is
said (5B.6).

``shopping_list_item.pick_id`` is the pick that alone put an item on the list. It is
cleared when anything else folds into the item, so taking a pick off removes only what
the pick added (5B.3).

Downgrade drops all three. What was picked and cooked is not recorded anywhere else;
the list keeps its items.

Revision ID: 0087
Revises: 0086
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0087"
down_revision = "0086"
branch_labels = None
depends_on = None


def _ref(
    name: str, target: str, *, ondelete: str | None = None, nullable: bool = False
) -> sa.Column:
    key = sa.ForeignKey(target, ondelete=ondelete)
    return sa.Column(name, UUID(as_uuid=True), key, nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "recipe_cooked",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _ref("recipe_id", "recipe.id", ondelete="CASCADE"),
        _ref("home_base_id", "home_base.id", ondelete="CASCADE"),
        sa.Column("cooked_on", sa.Date(), nullable=False),
        _ref("cooked_by", "app_user.id"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("recipe_id", "home_base_id", "cooked_on", name="uq_recipe_cooked_day"),
    )
    op.create_table(
        "dinner_pick",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _ref("home_base_id", "home_base.id", ondelete="CASCADE"),
        _ref("recipe_id", "recipe.id", ondelete="CASCADE"),
        sa.Column("picked_at", sa.DateTime(timezone=True), nullable=False),
        _ref("picked_by", "app_user.id"),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        _ref("cooked_id", "recipe_cooked.id", ondelete="SET NULL", nullable=True),
    )
    op.create_index(
        "uq_dinner_pick_open",
        "dinner_pick",
        ["home_base_id", "recipe_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index("ix_dinner_pick_recipe_id", "dinner_pick", ["recipe_id"])
    op.add_column(
        "shopping_list_item",
        _ref("pick_id", "dinner_pick.id", ondelete="SET NULL", nullable=True),
    )
    op.create_index("ix_shopping_list_item_pick_id", "shopping_list_item", ["pick_id"])


def downgrade() -> None:
    op.drop_index("ix_shopping_list_item_pick_id", table_name="shopping_list_item")
    op.drop_column("shopping_list_item", "pick_id")
    op.drop_table("dinner_pick")
    op.drop_table("recipe_cooked")
