"""The lines a recipe puts on a shopping list, what is made at home followed (17, 4A).

``@./basics/simple-syrup{1%fl oz}`` is made at home, so what is bought is the syrup's
own ingredients, at the share of a batch the line uses: the same share costing takes
(``recipe_cost_sources``), a range at its high (#604). Nothing is guessed: a reference
whose share can't be worked out is a ``SkippedLine`` that says why.

"Simple syrup" by name is followed too, when a recipe makes that ingredient and the
household has no product of it to buy (#606). One that can't be followed stays on the
list by name, so nothing is lost.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Ingredient, Recipe, RecipeIngredient, RecipePin
from app.schemas.plan import ReferenceProblem, SkippedLine
from app.services.recipe_cost_sources import share_of_batch


@dataclass(frozen=True, slots=True)
class ListLine:
    line: RecipeIngredient
    scale: Decimal
    pin: uuid.UUID | None  # the pin of the recipe the line is written in
    nested: bool  # from a recipe the added one refers to


async def survivor(db: AsyncSession, ingredient_id: uuid.UUID) -> Ingredient | None:
    """The ingredient a line resolves to today, following merges (as costing does)."""
    stmt = select(Ingredient).options(selectinload(Ingredient.measures))
    ingredient = (await db.execute(stmt.where(Ingredient.id == ingredient_id))).scalar_one_or_none()
    for _ in range(8):
        if ingredient is None or ingredient.merged_into is None:
            break
        ingredient = (
            await db.execute(stmt.where(Ingredient.id == ingredient.merged_into))
        ).scalar_one_or_none()
    return ingredient


async def _share(
    db: AsyncSession,
    line: RecipeIngredient,
    source: Recipe | None,
    ingredient: Ingredient | None = None,
) -> Decimal | ReferenceProblem:
    if source is None or source.status == "missing":
        return "no_recipe"
    if source.status == "parse_error":
        return "recipe_unreadable"
    if line.qty is None:
        return "no_quantity"
    if source.makes_qty is None or source.makes_unit is None:
        return "bad_yield" if source.makes_text else "no_yield"
    share = await share_of_batch(db, line, source, ingredient)
    if isinstance(share, str):
        return "yield_unit"
    # "0 ml" of a syrup needs none of it, and a list holds no zero amounts.
    return (share.factor if share.factor_high is None else share.factor_high) or "no_quantity"


@dataclass(frozen=True, slots=True)
class _Read:
    """One recipe, read once however many references reach it."""

    lines: list[RecipeIngredient]
    pins: dict[str, uuid.UUID]
    # By line followed: the recipe that makes it, and its share or, for a reference,
    # what stops it. A line on an ingredient is here only when it has a share.
    refs: dict[uuid.UUID, tuple[Recipe | None, Decimal | ReferenceProblem]]


# The recipe's lines on an ingredient a recipe makes and nobody sells here: no active
# product of it, nor of a kind of it (#525), which a line on it may be bought as.
_MADE = """
    SELECT ri.id
    FROM recipe_ingredient ri
    JOIN ingredient i ON i.id = ri.ingredient_id
    JOIN ingredient s ON s.id = coalesce(i.merged_into, i.id)
    WHERE ri.recipe_id = :id AND s.made_by_recipe_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM product p JOIN ingredient k ON k.id = p.ingredient_id
        WHERE p.active AND (k.id = s.id OR k.parent_id = s.id))
"""


async def _read(db: AsyncSession, recipe_id: uuid.UUID) -> _Read:
    rows = await db.execute(
        select(RecipePin.name_norm, RecipePin.product_id).where(RecipePin.recipe_id == recipe_id)
    )
    lines = await db.scalars(
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_id == recipe_id)
        .order_by(RecipeIngredient.seq)
    )
    read = _Read(lines=list(lines.all()), pins=dict(rows.tuples().all()), refs={})
    for line in read.lines:
        if line.resolution == "recipe":
            source = await db.get(Recipe, line.ref_recipe_id) if line.ref_recipe_id else None
            read.refs[line.id] = (source, await _share(db, line, source))
    made = set(await db.scalars(text(_MADE), {"id": recipe_id}))
    for line in read.lines:
        if line.id not in made or line.name_norm in read.pins or line.ingredient_id is None:
            continue
        ingredient = await survivor(db, line.ingredient_id)
        if ingredient is None or ingredient.made_by_recipe_id is None:
            continue
        source = await db.get(Recipe, ingredient.made_by_recipe_id)
        share = await _share(db, line, source, ingredient)
        if not isinstance(share, str):
            read.refs[line.id] = (source, share)
    return read


async def list_lines(
    db: AsyncSession,
    recipe_id: uuid.UUID,
    scale: Decimal,
    within: frozenset[uuid.UUID] = frozenset(),
    reads: dict[uuid.UUID, _Read] | None = None,
) -> AsyncIterator[ListLine | SkippedLine]:
    """The recipe's lines in order, a reference replaced by its recipe's lines, at any
    depth. ``within`` holds the recipes being followed, so a cycle ends where it closes."""
    here = within | {recipe_id}
    reads = {} if reads is None else reads
    if recipe_id not in reads:
        reads[recipe_id] = await _read(db, recipe_id)
    read = reads[recipe_id]
    for line in read.lines:
        # Negligible by name (salt, water) or not an ingredient: not on the list.
        # The indexer also flags a text or absent quantity ``negligible``; such a
        # line still adds its item, with the text as the note (17, 4A).
        if line.resolution in ("negligible", "ignored"):
            continue
        source, share = read.refs.get(line.id, (None, "no_recipe"))
        closes = source is not None and source.id in here
        if line.resolution != "recipe" and (closes or source is None):
            yield ListLine(line, scale, read.pins.get(line.name_norm), nested=bool(within))
            continue
        # Never a pin's: a reference is made, not bought (#526).
        if closes:
            share = "cycle"
        if source is None or isinstance(share, str):
            yield SkippedLine(
                raw_name=line.raw_name,
                reason="recipe",
                recipe_title=source.title if source is not None else None,
                problem=share if isinstance(share, str) else "no_recipe",
            )
            continue
        async for found in list_lines(db, source.id, scale * share, here, reads):
            yield found
