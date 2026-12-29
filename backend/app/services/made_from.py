"""What an ingredient is made from: 1 lime gives 30 ml of lime juice (07, 3D; #524, J1).

A household buys the fruit and its recipes measure the juice. The juice keeps its
own ingredient and says what one of the fruit gives. A recipe line on it that has no
price of its own, real, posted or on offer, and no recipe that makes it, then costs
from the fruit: the line's amount over the yield is a count of the fruit, costed as
that many of it would be, whole ones in the basket. The line's ``bridge_kind`` is
``made_from``, and it is unconfirmed until the yield is, and every bridge under it.

A pinned line keeps its product. The yield is one step: the fruit's own price is
used, never what the fruit is itself made from.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError
from app.models import Ingredient, RecipeCostLine, RecipeIngredient
from app.schemas.made_from import MadeFromIn, MadeFromOut
from app.services.recipe_alternatives import Terms
from app.services.recipe_cost_lines import (
    LineCost,
    OfferPrice,
    cost_line,
    qualifying_prices,
)
from app.services.units import build_context, load_units
from app.units import CanonicalQty, ConversionFailure, Provenance, convert
from app.units.derive import MadeFrom, pieces_for, whole_pieces

# --- costing --------------------------------------------------------------------------


async def _yield_of(
    db: AsyncSession, ingredient: Ingredient, source: Ingredient
) -> MadeFrom | ConversionFailure:
    """What one of ``source`` gives, in the ingredient's canonical unit."""
    assert ingredient.made_from_qty is not None and ingredient.made_from_unit  # noqa: S101
    context = await build_context(db, ingredient, None)
    per = convert(ingredient.made_from_qty, ingredient.made_from_unit, context)
    if isinstance(per, ConversionFailure):
        return per
    sure = ingredient.made_from_confirmed and not per.provenance.rests_on_unconfirmed
    return MadeFrom(source.name, per.qty, sure)


def _pieces(cost: LineCost, qty: Decimal, made_from: MadeFrom) -> CanonicalQty:
    assert cost.canonical_unit is not None  # noqa: S101
    crossed = Provenance(cost.bridge_kind or "none", None, cost.bridge_confirmed)  # type: ignore[arg-type]
    return pieces_for(CanonicalQty(qty, cost.canonical_unit, crossed), made_from)


def _as_pieces(line: RecipeIngredient, cost: LineCost, made_from: MadeFrom) -> RecipeIngredient:
    """The line as a count of the source, never added to the session. The juice's own
    yield is in ``cost`` already, so the fruit is counted as purchased."""
    assert cost.canonical_qty is not None  # noqa: S101
    high = cost.canonical_qty_high
    return RecipeIngredient(
        id=line.id,
        name_norm=line.name_norm,
        qty=_pieces(cost, cost.canonical_qty, made_from).qty,
        qty_high=_pieces(cost, high, made_from).qty if high is not None else None,
        qty_kind="range" if high is not None else "number",
        unit="each",
        yield_mode="as_purchased",
        negligible=False,
        resolution=line.resolution,
    )


def _whole(line: RecipeIngredient) -> RecipeIngredient:
    """The same count in whole pieces: nobody buys half a lime."""
    assert line.qty is not None  # noqa: S101
    return RecipeIngredient(
        id=line.id,
        name_norm=line.name_norm,
        qty=whole_pieces(line.qty),
        qty_high=whole_pieces(line.qty_high) if line.qty_high is not None else None,
        qty_kind=line.qty_kind,
        unit=line.unit,
        yield_mode=line.yield_mode,
        negligible=line.negligible,
        resolution=line.resolution,
    )


async def fill(
    db: AsyncSession,
    lines: Sequence[RecipeIngredient],
    costs: list[LineCost],
    ingredient_of: Callable[[RecipeIngredient], Ingredient | None],
    survivor: Callable[[AsyncSession, uuid.UUID], Awaitable[Ingredient | None]],
    pins: Mapping[str, uuid.UUID],
    offers: Mapping[uuid.UUID, list[OfferPrice]],
    terms: Terms,
) -> None:
    """Cost each unpriced line from what its ingredient is made from, in place."""
    sources: dict[int, Ingredient] = {}
    for i, cost in enumerate(costs):
        main = ingredient_of(lines[i])
        if (
            cost.status == "unpriced"
            and cost.source_recipe_id is None
            and cost.canonical_qty is not None
            and lines[i].name_norm not in pins
            and main is not None
            and main.made_from_ingredient_id is not None
        ):
            source = await survivor(db, main.made_from_ingredient_id)
            if source is not None and source.id != main.id:
                sources[i] = source
    if not sources:
        return
    wanted = {s.id for s in sources.values()}
    real = await qualifying_prices(db, wanted, terms.min_quality, terms.home_base_id)
    posted = await qualifying_prices(db, wanted, terms.min_quality, terms.home_base_id, posted=True)
    for i, source in sources.items():
        main = ingredient_of(lines[i])
        assert main is not None  # noqa: S101
        made_from = await _yield_of(db, main, source)
        if isinstance(made_from, ConversionFailure):
            continue
        own = costs[i]

        async def costed(line: RecipeIngredient, source: Ingredient = source) -> LineCost:
            return await cost_line(
                db,
                line,
                source,
                real.get(source.id, []),
                None,
                terms.basis,
                terms.window,
                terms.now,
                offers.get(source.id),
                posted.get(source.id),
            )

        pieces = _as_pieces(lines[i], own, made_from)
        cost = await costed(pieces)
        if cost.status not in ("priced", "posted"):
            continue
        # What is used stays a fraction; what is bought is whole pieces, then packs.
        bought = await costed(_whole(pieces))
        cost.basket_cost, cost.packs = bought.basket_cost, bought.packs
        cost.basket_cost_high, cost.packs_high = bought.basket_cost_high, bought.packs_high
        assert own.canonical_qty is not None  # noqa: S101
        estimated = _pieces(own, own.canonical_qty, made_from).provenance.rests_on_unconfirmed
        cost.bridge_kind = "made_from"
        cost.bridge_confirmed = not estimated and cost.bridge_confirmed is not False
        cost.yield_applied = own.yield_applied
        costs[i] = cost


# --- reading and setting ----------------------------------------------------------------


async def made_from_out(db: AsyncSession, ingredient: Ingredient) -> MadeFromOut | None:
    return (await _outs(db, {ingredient.id})).get(ingredient.id)


async def _outs(db: AsyncSession, ingredient_ids: set[uuid.UUID]) -> dict[uuid.UUID, MadeFromOut]:
    source = aliased(Ingredient)
    rows = await db.execute(
        select(
            Ingredient.id,
            source.id,
            source.name,
            Ingredient.made_from_qty,
            Ingredient.made_from_unit,
            Ingredient.made_from_confirmed,
        )
        .join(source, source.id == Ingredient.made_from_ingredient_id)
        .where(Ingredient.id.in_(ingredient_ids))
    )
    return {
        made_id: MadeFromOut(
            ingredient_id=source_id, ingredient_name=name, qty=qty, unit=unit, confirmed=confirmed
        )
        for made_id, source_id, name, qty, unit, confirmed in rows
    }


async def priced_through(
    db: AsyncSession, rows: Sequence[tuple[RecipeCostLine, RecipeIngredient]]
) -> dict[uuid.UUID, MadeFromOut]:
    """What priced each line costed from its ingredient's source, by the line's id."""
    made = {
        line.id: ri.ingredient_id
        for line, ri in rows
        if line.bridge_kind == "made_from" and ri.ingredient_id is not None
    }
    outs = await _outs(db, set(made.values())) if made else {}
    return {line_id: outs[ing_id] for line_id, ing_id in made.items() if ing_id in outs}


async def made_of(db: AsyncSession, ingredient_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """The ingredients made from one of these: a change to a fruit reaches its juice."""
    rows = await db.execute(
        select(Ingredient.id).where(Ingredient.made_from_ingredient_id.in_(ingredient_ids))
    )
    return set(rows.scalars())


async def set_made_from(db: AsyncSession, ingredient: Ingredient, payload: MadeFromIn) -> None:
    """Say what the ingredient is made from; commits."""
    source = await db.get(Ingredient, payload.ingredient_id)
    if source is None:
        raise ApiError(404, "not_found", "No such ingredient.")
    if not source.active:
        raise ApiError(409, "ingredient_inactive", "That ingredient is not active.")
    if source.id == ingredient.id:
        raise ApiError(422, "made_from_itself", "An ingredient can't be made from itself.")
    if payload.unit not in await load_units(db):
        raise ApiError(422, "unknown_unit", "No such unit.")
    name, canonical_unit = ingredient.name, ingredient.canonical_unit
    ingredient.made_from_ingredient_id = source.id
    ingredient.made_from_qty = payload.qty
    ingredient.made_from_unit = payload.unit
    ingredient.made_from_confirmed = payload.confirmed
    if isinstance(await _yield_of(db, ingredient, source), ConversionFailure):
        await db.rollback()
        raise ApiError(
            422,
            "made_from_unit",
            f"{name} is measured in {canonical_unit}, and that amount can't be converted to "
            "it. Use a unit of the same kind, or add a density.",
        )
    await db.commit()


async def clear_made_from(db: AsyncSession, ingredient: Ingredient) -> None:
    _clear(ingredient)
    await db.commit()


def _clear(ingredient: Ingredient) -> None:
    ingredient.made_from_ingredient_id = None
    ingredient.made_from_qty = None
    ingredient.made_from_unit = None
    ingredient.made_from_confirmed = False


async def carry(db: AsyncSession, survivor: Ingredient, loser: Ingredient) -> str | None:
    """An ingredient merge: what was made from the loser is made from the survivor, and
    the survivor takes the loser's own yield when it has none. Never itself. A yield
    that can't be converted to the survivor's unit would cost nothing and say nothing,
    so it is dropped, and the name of what it was made from is returned."""
    dropped = None
    if survivor.made_from_ingredient_id == loser.id:
        _clear(survivor)
    if survivor.made_from_ingredient_id is None and loser.made_from_ingredient_id not in (
        None,
        survivor.id,
    ):
        survivor.made_from_qty = loser.made_from_qty
        survivor.made_from_unit = loser.made_from_unit
        survivor.made_from_confirmed = loser.made_from_confirmed
        survivor.made_from_ingredient_id = loser.made_from_ingredient_id
        source = await db.get(Ingredient, loser.made_from_ingredient_id)
        assert source is not None  # the foreign key  # noqa: S101
        # A merge loads neither ingredient's measures, and may just have copied some.
        await db.flush()
        await db.refresh(survivor, ["measures"])
        if isinstance(await _yield_of(db, survivor, source), ConversionFailure):
            _clear(survivor)
            dropped = source.name
    await db.flush()
    await db.execute(
        update(Ingredient)
        .where(Ingredient.made_from_ingredient_id == loser.id)
        .values(made_from_ingredient_id=survivor.id)
        .execution_options(synchronize_session=False)
    )
    return dropped
