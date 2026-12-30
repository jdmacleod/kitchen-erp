"""Read models for recipe costing (07, 3D): a snapshot as the cost table shows it,
the committed history, and the list's cost column.

Line prices and converted quantities go through the unit-display layer, per lb,
oz, fl oz or each as the price book shows them (UI-3.10a); storage stays
metric. ``stale`` is decided at read time against ``stale_after_days``, as the
price book does, so an old price is never filtered out and never silently kept.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Ingredient,
    PriceObservation,
    Recipe,
    RecipeCostLine,
    RecipeCostSnapshot,
    RecipeIngredient,
)
from app.schemas.recipes import (
    CostCompleteness,
    CostHistoryItem,
    CostHistoryOut,
    CostLineHint,
    CostLineOut,
    CostPriceUsed,
    CostQuantity,
    CostTotals,
    RecipeCostOut,
    RecipeCostSummary,
    RecipeIngredientOut,
    UsdaLineOffer,
)
from app.services import (
    ingredient_parent,
    made_from,
    recipe_alternatives,
    recipe_bridges,
    recipe_costing,
    recipe_source_views,
    unit_display,
)
from app.services.pricebook_views import stale_after_days
from app.services.recipe_costing import _pins
from app.units import display
from app.units.table import SEED_UNITS, units_by_code

_UNITS = units_by_code(SEED_UNITS)

# What each line's price and product read as: names, so the table needs no
# lookups. Keyed by the observation and the product rather than the snapshot,
# so an unsaved per-kitchen view (``compute_view``) reads the same way.
_USED_SQL = """
    SELECT o.id AS observation_id,
           o.observed_at, o.vendor_location_id AS location_id, vl.name AS location_name,
           v.id AS vendor_id, v.name AS vendor_name
    FROM price_observation o
    JOIN vendor_location vl ON vl.id = o.vendor_location_id
    JOIN vendor v ON v.id = vl.vendor_id
    WHERE o.id = ANY(CAST(:ids AS uuid[]))
"""
_PRODUCTS_SQL = """
    SELECT id AS product_id, name AS product_name, brand
    FROM product WHERE id = ANY(CAST(:ids AS uuid[]))
"""
# Posted (listing) prices of the unpriced lines' ingredients, at any active store
# of any kitchen, for the hints: an unpriced line says a posted price is in sight
# (#522, #523). Only the kitchen scoping and min_quality are dropped (M3), so a
# closed store or an inactive product is never named.
_POSTED_SQL = """
    SELECT DISTINCT ON (oa.product_id, v.id, vl.home_base_id)
           oa.product_id, p.name AS product_name, p.ingredient_id,
           v.name AS store_name, vl.home_base_id
    FROM offer_applicable_all oa
    JOIN product p ON p.id = oa.product_id AND p.active
    JOIN ingredient i ON i.id = p.ingredient_id
    JOIN vendor_location vl ON vl.id = oa.applies_to_location_id
    JOIN vendor v ON v.id = vl.vendor_id AND v.active
    WHERE oa.source = 'listing'
      AND oa.norm_unit_price IS NOT NULL AND oa.norm_unit = i.canonical_unit
      AND p.ingredient_id = ANY(CAST(:ids AS uuid[]))
    ORDER BY oa.product_id, v.id, vl.home_base_id, oa.observed_at DESC
"""
_PINNED_SQL = """
    SELECT p.id AS product_id, p.name AS product_name, p.ingredient_id, i.name AS ingredient_name,
           i.parent_id
    FROM product p JOIN ingredient i ON i.id = p.ingredient_id
    WHERE p.id = ANY(CAST(:ids AS uuid[]))
"""


async def _hints(
    db: AsyncSession,
    rows: list[tuple[RecipeCostLine, RecipeIngredient]],
    pins: dict[str, uuid.UUID],
    home_base_id: uuid.UUID | None,
) -> dict[uuid.UUID, CostLineHint]:
    """Each unpriced line's hint, when it has one (``CostLineHint``)."""
    unpriced = [(line, ri) for line, ri in rows if line.status == "unpriced" and ri.ingredient_id]
    if not unpriced:
        return {}
    pinned_ids = [str(pins[ri.name_norm]) for _, ri in unpriced if ri.name_norm in pins]
    pinned = {}
    if pinned_ids:
        found = await db.execute(text(_PINNED_SQL), {"ids": pinned_ids})
        pinned = {r["product_id"]: r for r in found.mappings()}
    ids = [str(i) for i in {ri.ingredient_id for _, ri in unpriced}]
    posted = list((await db.execute(text(_POSTED_SQL), {"ids": ids})).mappings())
    out: dict[uuid.UUID, CostLineHint] = {}
    for line, ri in unpriced:
        pin = pins.get(ri.name_norm)
        moved = pinned.get(pin) if pin is not None else None
        if moved is not None and ri.ingredient_id not in (
            moved["ingredient_id"],
            moved["parent_id"],  # a kind of it still fulfils the line (#525)
        ):
            out[line.id] = CostLineHint(
                kind="pin_moved",
                product_name=moved["product_name"],
                ingredient_name=moved["ingredient_name"],
            )
            continue
        mine = [r for r in posted if r["ingredient_id"] == ri.ingredient_id]
        here = [r for r in mine if home_base_id is None or r["home_base_id"] == home_base_id]
        others = [r for r in here if r["product_id"] != pin]
        if pin is not None and others and not any(r["product_id"] == pin for r in here):
            out[line.id] = CostLineHint(
                kind="posted_other_product", product_name=others[0]["product_name"]
            )
            continue
        away = [r for r in mine if pin is None or r["product_id"] == pin]
        if home_base_id is not None and away and not here:
            out[line.id] = CostLineHint(
                kind="posted_outside_kitchen", store_name=away[0]["store_name"]
            )
    return out


async def _used(db: AsyncSession, lines: list[RecipeCostLine]) -> dict[uuid.UUID, dict[str, Any]]:
    """Each line's price and product as names, keyed by the line's id."""
    observations = [line.observation_id for line in lines if line.observation_id is not None]
    products = [line.product_id for line in lines if line.product_id is not None]
    seen: dict[uuid.UUID, dict[str, Any]] = {}
    if observations:
        rows = await db.execute(text(_USED_SQL), {"ids": [str(i) for i in observations]})
        seen = {r["observation_id"]: dict(r) for r in rows.mappings()}
    named: dict[uuid.UUID, dict[str, Any]] = {}
    if products:
        rows = await db.execute(text(_PRODUCTS_SQL), {"ids": [str(i) for i in products]})
        named = {r["product_id"]: dict(r) for r in rows.mappings()}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for line in lines:
        used = dict(seen.get(line.observation_id, {})) if line.observation_id else {}
        if line.product_id:
            used.update(named.get(line.product_id, {}))
        out[line.id] = used
    return out


def _totals(row: RecipeCostSnapshot) -> CostTotals:
    return CostTotals(
        consumed_cost=row.consumed_cost,
        consumed_cost_high=row.consumed_cost_high,
        basket_cost=row.basket_cost,
        basket_cost_high=row.basket_cost_high,
        per_serving=row.per_serving,
        posted_consumed_cost=row.posted_consumed_cost,
        posted_consumed_cost_high=row.posted_consumed_cost_high,
        posted_basket_cost=row.posted_basket_cost,
        posted_basket_cost_high=row.posted_basket_cost_high,
    )


def display_qty(qty: Decimal | None, canonical_unit: str, mass: str | None) -> Decimal | None:
    """A canonical quantity restated in its display unit (2 places, 3 below 1)."""
    if qty is None:
        return None
    code = display.display_unit(canonical_unit, unit_display.system(), mass or "lb")
    if code is None:
        return None
    if code == "each":
        return display.round_price(qty)
    return display.round_price(qty / _UNITS[code].to_base_factor)


def _quantity(line: RecipeCostLine, mass: str | None) -> CostQuantity | None:
    if line.canonical_qty is None or line.canonical_unit is None:
        return None
    return CostQuantity(
        canonical_qty=line.canonical_qty,
        canonical_qty_high=line.canonical_qty_high,
        canonical_unit=line.canonical_unit,
        display_qty=display_qty(line.canonical_qty, line.canonical_unit, mass),
        display_qty_high=display_qty(line.canonical_qty_high, line.canonical_unit, mass),
        display_unit=unit_display.label(line.canonical_unit, mass),
    )


_OFFERED_SQL = """
    SELECT vl.id AS location_id, vl.name AS location_name, v.id AS vendor_id,
           v.name AS vendor_name, p.id AS product_id, p.name AS product_name, p.brand
    FROM vendor_location vl JOIN vendor v ON v.id = vl.vendor_id, product p
    WHERE vl.id = :location AND p.id = :product
"""


async def _offered(db: AsyncSession, offer: recipe_costing.OfferPrice) -> dict[str, Any]:
    """What an offer-priced line names: the store and product, the offer, and whether
    its price rests on the product's size (an estimate)."""
    row = (
        (
            await db.execute(
                text(_OFFERED_SQL), {"location": offer.location_id, "product": offer.product_id}
            )
        )
        .mappings()
        .one()
    )
    return dict(row) | {"flyer_offer_id": offer.offer_id, "estimate": offer.estimate}


def _price(
    line: RecipeCostLine, used: dict[str, Any] | None, mass: str | None, now: datetime, stale: int
) -> CostPriceUsed | None:
    if line.norm_unit_price is None or line.canonical_unit is None:
        return None
    shown = unit_display.shown(line.norm_unit_price, line.canonical_unit, mass)
    used = used or {}
    observed_at = used.get("observed_at")
    return CostPriceUsed(
        norm_unit_price=line.norm_unit_price,
        norm_unit=line.canonical_unit,
        display_unit_price=shown.price if shown else None,
        display_unit=shown.unit if shown else None,
        product_id=used.get("product_id"),
        product_name=used.get("product_name"),
        brand=used.get("brand"),
        vendor_id=used.get("vendor_id"),
        vendor_name=used.get("vendor_name"),
        location_id=used.get("location_id"),
        location_name=used.get("location_name"),
        observation_id=line.observation_id,
        observed_at=observed_at,
        stale=observed_at is not None and (now - observed_at) > timedelta(days=stale),
        flyer_offer_id=used.get("flyer_offer_id"),
        estimate=used.get("estimate", False),
    )


def _offer_out(offer: recipe_bridges.LineOffer | None) -> UsdaLineOffer | None:
    if offer is None:
        return None
    return UsdaLineOffer(
        ingredient_id=offer.ingredient_id,
        kind="density" if offer.kind == "density" else "measure",
        density_portion_id=offer.density_portion_id,
        measure_label=offer.measure_label,
        text=offer.text,
    )


async def cost_out(
    db: AsyncSession,
    snapshot: RecipeCostSnapshot,
    lines_in: list[tuple[RecipeCostLine, RecipeIngredient]] | None = None,
    *,
    home_base_id: uuid.UUID | None = None,
    offered: dict[uuid.UUID, recipe_costing.OfferPrice] | None = None,
) -> RecipeCostOut:
    """The snapshot as the cost table shows it.

    ``offered`` names, by line id, the offer that priced each line under the
    per-kitchen view's ``offers`` basis (18, X2).

    ``lines_in`` carries the unsaved lines of a per-kitchen view
    (``recipe_costing.compute_view``), which has no rows to read back; stored
    snapshots leave it out. ``home_base_id`` is echoed so the client knows which
    kitchen the figures are for.
    """
    rows = (
        list(lines_in)
        if lines_in is not None
        else (
            await db.execute(
                select(RecipeCostLine, RecipeIngredient)
                .join(RecipeIngredient, RecipeIngredient.id == RecipeCostLine.recipe_ingredient_id)
                .where(RecipeCostLine.snapshot_id == snapshot.id)
                .order_by(RecipeIngredient.seq)
            )
        ).all()
    )
    used = await _used(db, [line for line, _ in rows])
    for line_id, offer in (offered or {}).items():
        used[line_id] = await _offered(db, offer)
    offers = await recipe_bridges.offers_for(db, [(line, ri) for line, ri in rows])
    ingredient_ids = {ri.ingredient_id for _, ri in rows if ri.ingredient_id is not None}
    names: dict[uuid.UUID, str] = {}
    if ingredient_ids:
        found = await db.execute(
            select(Ingredient.id, Ingredient.name).where(Ingredient.id.in_(ingredient_ids))
        )
        names = dict(found.all())
    pins = await _pins(db, snapshot.recipe_id)
    alternatives = await recipe_alternatives.priced_as(db, [(line, ri) for line, ri in rows], pins)
    through = await made_from.priced_through(db, [(line, ri) for line, ri in rows])
    kinds = await ingredient_parent.kinds_used(db, [(line, ri) for line, ri in rows])
    # The ingredient whose quantity and price a line shows, when not its own.
    shown_as = {line_id: ing_id for line_id, (ing_id, _) in alternatives.items()}
    shown_as |= {line_id: source.ingredient_id for line_id, source in through.items()}
    masses = await unit_display.mass_units(db, ingredient_ids | set(shown_as.values()))
    hints = await _hints(db, rows, pins, home_base_id)
    sources = await recipe_source_views.line_sources(db, snapshot, rows, home_base_id)
    now = datetime.now(UTC)
    stale = stale_after_days()
    lines: list[CostLineOut] = []
    for line, ri in rows:
        used_ingredient = shown_as.get(line.id, ri.ingredient_id)
        mass = masses.get(used_ingredient) if used_ingredient else None
        lines.append(
            CostLineOut(
                id=line.id,
                line=RecipeIngredientOut.model_validate(ri).model_copy(
                    update={"ingredient_name": names.get(ri.ingredient_id)}
                ),
                yield_mode=ri.yield_mode,
                pinned=ri.name_norm in pins,
                status=line.status,
                failure_code=line.failure_code,
                quantity=_quantity(line, mass),
                yield_applied=line.yield_applied,
                yield_assumed=line.yield_applied is not None and line.yield_applied == 1,
                bridge_kind=line.bridge_kind,
                bridge_confirmed=line.bridge_confirmed,
                price=_price(line, used.get(line.id), mass, now, stale),
                consumed_cost=line.consumed_cost,
                consumed_cost_high=line.consumed_cost_high,
                basket_cost=line.basket_cost,
                basket_cost_high=line.basket_cost_high,
                packs=line.packs,
                packs_high=line.packs_high,
                # A line from a recipe offers no shelf price, USDA value or density.
                usda_offer=None if line.id in sources else _offer_out(offers.get(line.id)),
                hint=hints.get(line.id),
                alternative=alternatives.get(line.id, (None, None))[1],
                made_from=through.get(line.id),
                kind_used=kinds.get(line.id),
                **sources.get(line.id, {}),
            )
        )
    return RecipeCostOut(
        id=snapshot.id,
        recipe_id=snapshot.recipe_id,
        basis=snapshot.basis,
        window_days=snapshot.window_days,
        min_quality=snapshot.min_quality,
        content_hash=snapshot.content_hash,
        head_commit=snapshot.head_commit,
        provisional=snapshot.provisional,
        computed_at=snapshot.computed_at,
        home_base_id=home_base_id,
        stale_after_days=stale,
        totals=_totals(snapshot),
        completeness=CostCompleteness(
            lines_total=snapshot.lines_total,
            lines_priced=snapshot.lines_priced,
            lines_unpriced=snapshot.lines_unpriced,
            lines_unconvertible=snapshot.lines_unconvertible,
            lines_unmapped=snapshot.lines_unmapped,
            lines_negligible=snapshot.lines_negligible,
            lines_posted=snapshot.lines_posted,
            lines_partial=snapshot.lines_partial,
        ),
        unconfirmed_share=snapshot.unconfirmed_share,
        posted_share=snapshot.posted_share,
        makes_unit_cost=await _makes_unit_cost(db, snapshot, home_base_id),
        lines=lines,
    )


async def _makes_unit_cost(
    db: AsyncSession, snapshot: RecipeCostSnapshot, home_base_id: uuid.UUID | None
):
    recipe = await db.get(Recipe, snapshot.recipe_id)
    if recipe is None or recipe.makes_qty is None:
        return None
    return await recipe_source_views.cost_unit_cost(db, recipe, snapshot, home_base_id)


async def history_out(db: AsyncSession, recipe: Recipe, basis: str) -> CostHistoryOut:
    """Committed (non-provisional) snapshots of the recipe under a basis, oldest first."""
    rows = (
        (
            await db.execute(
                select(RecipeCostSnapshot)
                .where(
                    RecipeCostSnapshot.recipe_id == recipe.id,
                    RecipeCostSnapshot.basis == basis,
                    RecipeCostSnapshot.provisional.is_(False),
                )
                .order_by(RecipeCostSnapshot.computed_at, RecipeCostSnapshot.id)
            )
        )
        .scalars()
        .all()
    )
    return CostHistoryOut(
        basis=basis,
        items=[
            CostHistoryItem(
                id=row.id,
                content_hash=row.content_hash,
                head_commit=row.head_commit,
                computed_at=row.computed_at,
                window_days=row.window_days,
                min_quality=row.min_quality,
                totals=_totals(row),
                lines_priced=row.lines_priced,
                lines_total=row.lines_total,
                lines_posted=row.lines_posted,
            )
            for row in rows
        ],
    )


async def summaries(db: AsyncSession, recipes: list[Recipe]) -> dict[uuid.UUID, RecipeCostSummary]:
    """Each recipe's default ``latest`` snapshot of its current content, when it has one."""
    if not recipes:
        return {}
    by_id = {r.id: r for r in recipes}
    rows = (
        (
            await db.execute(
                select(RecipeCostSnapshot).where(
                    RecipeCostSnapshot.recipe_id.in_(by_id),
                    RecipeCostSnapshot.basis == "latest",
                    RecipeCostSnapshot.window_days.is_(None),
                    RecipeCostSnapshot.min_quality.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    current = [row for row in rows if row.content_hash == by_id[row.recipe_id].content_hash]
    stale = await _posted_stale(db, [row.id for row in current if row.lines_posted])
    return {
        row.recipe_id: RecipeCostSummary(
            consumed_cost=row.consumed_cost,
            consumed_cost_high=row.consumed_cost_high,
            basket_cost=row.basket_cost,
            basket_cost_high=row.basket_cost_high,
            per_serving=row.per_serving,
            posted_consumed_cost=row.posted_consumed_cost,
            posted_consumed_cost_high=row.posted_consumed_cost_high,
            posted_basket_cost=row.posted_basket_cost,
            posted_basket_cost_high=row.posted_basket_cost_high,
            posted_share=row.posted_share,
            lines_priced=row.lines_priced,
            lines_total=row.lines_total,
            lines_negligible=row.lines_negligible,
            lines_posted=row.lines_posted,
            lines_partial=row.lines_partial,
            posted_stale=row.id in stale,
            provisional=row.provisional,
            computed_at=row.computed_at,
        )
        for row in current
    }


async def _posted_stale(db: AsyncSession, snapshot_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """The snapshots with a line on a posted price older than ``stale_after_days``."""
    if not snapshot_ids:
        return set()
    since = datetime.now(UTC) - timedelta(days=stale_after_days())
    rows = await db.execute(
        select(RecipeCostLine.snapshot_id)
        .join(PriceObservation, PriceObservation.id == RecipeCostLine.observation_id)
        .where(
            RecipeCostLine.snapshot_id.in_(snapshot_ids),
            RecipeCostLine.status == "posted",
            PriceObservation.observed_at < since,
        )
        .distinct()
    )
    return set(rows.scalars())
