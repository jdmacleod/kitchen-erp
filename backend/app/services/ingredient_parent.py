"""What an ingredient is a kind of (07, 3D; #525, rulings of 2026-12-29).

Bourbon is a kind of whiskey. A recipe line that says "whiskey" takes the price of a
whiskey product when one has a receipt or shelf price, and of a bourbon when none does;
a line that says "bourbon" takes only a bourbon's. The costing reads the kinds' prices
in ``recipe_cost_lines.qualifying_prices``; this module keeps the link.

One level: an ingredient with a parent can't have kinds. Both are measured in the same
canonical unit, since a price is kept per canonical unit.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import case, literal, select, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError
from app.models import Ingredient, Product, RecipeCostLine, RecipeIngredient
from app.schemas.ingredient_parent import RelatedIngredient


async def parent_out(db: AsyncSession, ingredient: Ingredient) -> RelatedIngredient | None:
    if ingredient.parent_id is None:
        return None
    parent = await db.get(Ingredient, ingredient.parent_id)
    return RelatedIngredient(id=parent.id, name=parent.name) if parent is not None else None


async def kinds_out(db: AsyncSession, ingredient_id: uuid.UUID) -> list[RelatedIngredient]:
    rows = await db.execute(
        select(Ingredient.id, Ingredient.name)
        .where(Ingredient.parent_id == ingredient_id, Ingredient.active)
        .order_by(Ingredient.name)
    )
    return [RelatedIngredient(id=i, name=name) for i, name in rows]


async def _has_kinds(db: AsyncSession, ingredient_id: uuid.UUID) -> bool:
    """Counting inactive ones: a kind made active again must not make two levels."""
    found = select(Ingredient.id).where(Ingredient.parent_id == ingredient_id).limit(1)
    return await db.scalar(found) is not None


async def parents_of(db: AsyncSession, ingredient_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """What these are kinds of: a change to a bourbon's price reaches whiskey's lines."""
    rows = await db.execute(
        select(Ingredient.parent_id).where(
            Ingredient.id.in_(ingredient_ids), Ingredient.parent_id.is_not(None)
        )
    )
    return {i for i in rows.scalars() if i is not None}


async def kinds_used(
    db: AsyncSession, rows: Sequence[tuple[RecipeCostLine, RecipeIngredient]]
) -> dict[uuid.UUID, str]:
    """The kind whose product priced each line, by the line's id, when it is a kind of
    the line's own ingredient."""
    used = {
        line.id: (line.product_id, ri.ingredient_id)
        for line, ri in rows
        if line.product_id is not None
        and ri.ingredient_id is not None
        and line.status in ("priced", "posted")
        and line.bridge_kind != "made_from"
    }
    if not used:
        return {}
    found = await db.execute(
        select(Product.id, Ingredient.parent_id, Ingredient.name)
        .join(Ingredient, Ingredient.id == Product.ingredient_id)
        .where(Product.id.in_({p for p, _ in used.values()}), Ingredient.parent_id.is_not(None))
    )
    kind_of = {product_id: (parent_id, name) for product_id, parent_id, name in found}
    return {
        line_id: kind_of[product_id][1]
        for line_id, (product_id, ingredient_id) in used.items()
        if product_id in kind_of and kind_of[product_id][0] == ingredient_id
    }


async def _locked(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, Ingredient]:
    """The rows, held until the commit: two links made at once can't build two levels."""
    rows = await db.execute(
        select(Ingredient)
        .where(Ingredient.id.in_(ids))
        .order_by(Ingredient.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {i.id: i for i in rows.scalars()}


async def set_parent(
    db: AsyncSession, ingredient: Ingredient, parent_id: uuid.UUID
) -> uuid.UUID | None:
    """Say what the ingredient is a kind of; commits. Returns the parent it had."""
    if parent_id == ingredient.id:
        raise ApiError(422, "parent_itself", "An ingredient can't be a kind of itself.")
    rows = await _locked(db, {ingredient.id, parent_id})
    parent = rows.get(parent_id)
    if parent is None:
        raise ApiError(404, "not_found", "No such ingredient.")
    if not parent.active:
        raise ApiError(409, "ingredient_inactive", "That ingredient is not active.")
    if parent.parent_id is not None:
        above = await db.get(Ingredient, parent.parent_id)
        assert above is not None  # the foreign key  # noqa: S101
        raise ApiError(
            409,
            "parent_is_kind",
            f"{parent.name} is itself a kind of {above.name}. Choose {above.name} instead.",
        )
    if await _has_kinds(db, ingredient.id):
        raise ApiError(
            409,
            "has_kinds",
            f"{ingredient.name} has kinds of its own, so it can't be a kind of something else.",
        )
    if parent.canonical_unit != ingredient.canonical_unit:
        raise ApiError(
            422,
            "parent_unit",
            f"{ingredient.name} is measured in {ingredient.canonical_unit} and {parent.name} in "
            f"{parent.canonical_unit}. Give them the same unit first.",
        )
    before = ingredient.parent_id
    ingredient.parent_id = parent.id
    await db.commit()
    return before


async def clear_parent(db: AsyncSession, ingredient: Ingredient) -> uuid.UUID | None:
    """Clear the link; commits. Returns the parent it had, read under the lock, so a
    link another request just moved is the one whose lines are costed again."""
    ingredient = (await _locked(db, {ingredient.id}))[ingredient.id]
    before = ingredient.parent_id
    ingredient.parent_id = None
    await db.commit()
    return before


async def carry(db: AsyncSession, survivor: Ingredient, loser: Ingredient) -> set[uuid.UUID]:
    """An ingredient merge, keeping one level. The loser's kinds become the survivor's,
    or its parent's when it is a kind itself; the survivor takes the loser's parent when
    it has neither a parent nor kinds. A kind in another unit than its new parent is
    unlinked. Returns the parents left without the loser, whose lines need costing again."""
    if survivor.parent_id == loser.id:
        survivor.parent_id = None
    before = loser.parent_id
    await db.flush()
    top = survivor
    if survivor.parent_id is not None:
        top = await db.get(Ingredient, survivor.parent_id) or survivor
    await db.execute(
        update(Ingredient)
        .where(Ingredient.parent_id == loser.id, Ingredient.id != survivor.id)
        .values(
            parent_id=case(
                (
                    Ingredient.canonical_unit == top.canonical_unit,
                    literal(top.id, UUID(as_uuid=True)),
                )
            )
        )
        .execution_options(synchronize_session=False)
    )
    loser.parent_id = None
    if before is None or before == survivor.id:
        return set()
    if survivor.parent_id is None and not await _has_kinds(db, survivor.id):
        parent = await db.get(Ingredient, before)
        if parent is not None and parent.canonical_unit == survivor.canonical_unit:
            survivor.parent_id = before
    await db.flush()
    return {before}


def fulfils(line_ingredient_id: uuid.UUID):
    """SQL: the ids of the ingredients whose products fulfil a line on this one."""
    kind = aliased(Ingredient)
    return select(kind.id).where(
        (kind.id == line_ingredient_id) | (kind.parent_id == line_ingredient_id)
    )
