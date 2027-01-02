"""Costing a line from an alternative its note names (07, 3D; #434).

Ruling of 2026-11-17: a line is costed at its main ingredient, and an alternative
prices it only when the main one has no price. "No price" is no real, posted or
offer price and no recipe that makes it. A pinned line keeps its product, a line
with no ingredient stays unmapped (it needs a person first), and a main ingredient
that has a price but can't be converted keeps its failure: the fix is the conversion.

An alternative takes the line's own quantity, with its own density, measures and
yield. The first one written with a real price wins, then the first with a posted
price. One with an amount of its own ("or 1 tsp dried fern") is never costed, since
the line's amount isn't its amount. Names are matched exactly, as recipe lines are
(``recipe_lookup.lookup``); one that matches nothing is ignored, never queued.

Alternatives are read from the stored note each time and kept nowhere, so what a
name matches is what the catalog says now.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.catalog.names import normalize_name
from app.models import Ingredient, Product, RecipeCostLine, RecipeIngredient
from app.recipes.alternatives import alternatives_of, described_alternatives, has_own_amount
from app.services.recipe_cost_lines import (
    Basis,
    LineCost,
    OfferPrice,
    QualifyingPrice,
    cost_line,
    qualifying_prices,
)
from app.services.run_cache import once

Prices = Mapping[uuid.UUID, list[QualifyingPrice]]


@dataclass(frozen=True, slots=True)
class Terms:
    """What a recipe is being costed under."""

    basis: Basis
    window: int | None
    min_quality: int | None
    home_base_id: uuid.UUID | None
    now: datetime


async def _matched(db: AsyncSession, notes: Collection[str]) -> dict[str, dict[uuid.UUID, str]]:
    """Each note's alternatives as ingredient ids, in the order written, with what the
    note says of each: "fern cheese, shredded" is measured by its own cup."""
    # Imported here: the lookup imports the catalog, which imports the costing.
    from app.services.recipe_lookup import load_context, lookup

    ctx = await once(db, "lookup", lambda: load_context(db))
    out: dict[str, dict[uuid.UUID, str]] = {}
    for note in notes:
        found: dict[uuid.UUID, str] = {}
        for name, words in described_alternatives(note).items():
            key = normalize_name(name)
            if has_own_amount(name) or not key or key in ctx.negligible or key in ctx.ignored:
                continue
            hit = lookup(ctx, key)
            if hit is not None and hit.id not in found:
                found[hit.id] = words
        out[note] = found
    return out


def _may_take_one(line: RecipeIngredient, cost: LineCost, pins: Mapping[str, uuid.UUID]) -> bool:
    return (
        cost.status in ("unpriced", "unconvertible")
        and cost.source_recipe_id is None
        and line.ingredient_id is not None
        and line.name_norm not in pins
        and bool(alternatives_of(line.note))
    )


async def fill(
    db: AsyncSession,
    lines: Sequence[RecipeIngredient],
    costs: list[LineCost],
    ingredient_of: Callable[[RecipeIngredient], Ingredient | None],
    pins: Mapping[str, uuid.UUID],
    prices: Prices,
    offers: Mapping[uuid.UUID, list[OfferPrice]],
    terms: Terms,
) -> None:
    """Cost each line whose main ingredient has no price from its first alternative
    that has one, in place. Nothing is read when no line can take one."""
    open_lines = [i for i, c in enumerate(costs) if _may_take_one(lines[i], c, pins)]
    if not open_lines:
        return
    matched = await _matched(db, {lines[i].note or "" for i in open_lines})
    wanted = {alt for ids in matched.values() for alt in ids}
    if not wanted:
        return
    rows = await db.execute(
        select(Ingredient)
        .options(selectinload(Ingredient.measures))
        .where(Ingredient.id.in_(wanted))
    )
    alternatives = {ing.id: ing for ing in rows.scalars()}
    mains = {ing.id for i in open_lines if (ing := ingredient_of(lines[i])) is not None}
    real = await qualifying_prices(db, wanted, terms.min_quality, terms.home_base_id)
    posted = await qualifying_prices(
        db, wanted | mains, terms.min_quality, terms.home_base_id, posted=True
    )
    for i in open_lines:
        line, main = lines[i], ingredient_of(lines[i])
        if main is None or prices.get(main.id) or posted.get(main.id) or offers.get(main.id):
            continue
        # Real prices of every alternative first, then posted ones.
        for last_resort in (None, posted):
            priced = None
            for alt_id, words in matched[line.note or ""].items():
                alternative = alternatives.get(alt_id)
                if alternative is None or alt_id == main.id:
                    continue
                cost = await cost_line(
                    db,
                    line,
                    alternative,
                    real.get(alt_id, []),
                    None,
                    terms.basis,
                    terms.window,
                    terms.now,
                    offers.get(alt_id),
                    last_resort.get(alt_id) if last_resort is not None else None,
                    words,
                )
                if cost.status in ("priced", "posted"):
                    priced = cost
                    break
            if priced is not None:
                costs[i] = priced
                break


async def recipes_with_any(db: AsyncSession) -> dict[uuid.UUID, set[str]]:
    """Every recipe with a line whose note names an alternative, and those notes."""
    rows = await db.execute(
        select(RecipeIngredient.recipe_id, RecipeIngredient.note)
        .where(RecipeIngredient.note.op("~*")(r"(^|;)\s*or\s"))
        .distinct()
    )
    out: dict[uuid.UUID, set[str]] = {}
    for recipe_id, note in rows:
        if alternatives_of(note):
            out.setdefault(recipe_id, set()).add(note)
    return out


async def recipes_naming(db: AsyncSession, ingredient_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The recipes with a line that names one of the ingredients as an alternative."""
    recipes = await recipes_with_any(db)
    if not recipes:
        return set()
    matched = await _matched(db, set().union(*recipes.values()))
    wanted = set(ingredient_ids)
    return {r for r, notes in recipes.items() if any(wanted & {*matched[n]} for n in notes)}


async def priced_as(
    db: AsyncSession,
    rows: Sequence[tuple[RecipeCostLine, RecipeIngredient]],
    pins: Mapping[str, uuid.UUID],
) -> dict[uuid.UUID, tuple[uuid.UUID, str]]:
    """The alternative that priced each line, by the line's id: the ingredient of the
    product used, when it is neither the line's own nor a kind of it (#525)."""
    maybe = [
        (line, ri)
        for line, ri in rows
        if line.product_id is not None
        and line.status in ("priced", "posted")
        and line.bridge_kind != "made_from"  # the fruit its own ingredient comes from
        and ri.ingredient_id is not None
        and ri.name_norm not in pins
        and alternatives_of(ri.note)
    ]
    if not maybe:
        return {}
    found = await db.execute(
        select(Product.id, Ingredient.id, Ingredient.name, Ingredient.parent_id)
        .join(Ingredient, Ingredient.id == Product.ingredient_id)
        .where(Product.id.in_({line.product_id for line, _ in maybe}))
    )
    of, parent_of = {}, {}
    for product_id, ing_id, name, parent_id in found:
        of[product_id] = (ing_id, name)
        parent_of[product_id] = parent_id
    return {
        line.id: of[line.product_id]
        for line, ri in maybe
        if line.product_id in of
        and ri.ingredient_id not in (of[line.product_id][0], parent_of[line.product_id])
    }
