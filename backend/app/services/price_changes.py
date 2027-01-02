"""Price changes since last time (20, 2Y-1): what was bought again, and for how much.

Reads the recorded prices behind committed purchases and hands them to
``app.catalog.price_changes``, which does the arithmetic. Worked out on each request
and never stored, so correcting a purchase shows at once.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import cpi as cpi_calc
from app.catalog import cpi_areas, weekly
from app.catalog import price_changes as calc
from app.catalog.alcohol import is_alcohol
from app.core.config import get_settings
from app.schemas.price_changes import (
    ByStore,
    ChangeCounts,
    ChangePeriod,
    ChangeProduct,
    ChangeQuarter,
    ChangeSide,
    ChangeTotal,
    CpiArea,
    LastWeek,
    ListedGroup,
    PriceChangesOut,
    PriceChangeTrend,
    RepeatPurchase,
    RepeatPurchaseList,
    StoreChanges,
    StoreFilter,
)
from app.services import cpi, unit_display
from app.services.pagination import decode_keyset, encode_keyset
from app.services.regular_prices import regular_prices

_FOUR = Decimal("0.0001")
_TWO = Decimal("0.01")
_ONE = Decimal("0.1")

# Every price a committed purchase recorded, under the product it is merged into: those
# from the period's start on, and each product's last purchase before it, which may be
# years back and is then counted as too old. Nothing earlier can be in a pair.
# A chain's branches share their prices (``price_scope``), so they are one store.
# The columns are ``calc.Bought``'s, in its order.
_BOUGHT_SQL = text(
    """
    WITH priced AS MATERIALIZED (
        SELECT p.id AS product_id, pu.id AS purchase_id, o.id AS observation_id,
               pu.purchased_at, o.price, o.qty, o.unit,
               CASE WHEN v.price_scope = 'chain' THEN v.id ELSE vl.id END AS store, l.seq
        FROM price_observation o
        JOIN purchase_line l ON l.id = o.purchase_line_id AND l.removed_at IS NULL
        JOIN purchase pu ON pu.id = l.purchase_id AND pu.status = 'committed'
        JOIN product written ON written.id = o.product_id
        JOIN product p ON p.id = COALESCE(written.merged_into, written.id)
        JOIN vendor_location vl ON vl.id = pu.vendor_location_id
        JOIN vendor v ON v.id = vl.vendor_id
        WHERE o.price > 0 AND o.source <> 'listing'
          AND l.line_kind = 'item' AND l.resolution NOT IN ('supply', 'ignored')
          AND NOT EXISTS (
              SELECT 1 FROM price_observation_void x WHERE x.observation_id = o.id
          )
    ), before AS (
        SELECT DISTINCT ON (product_id) product_id, purchase_id
        FROM priced WHERE purchased_at < :start
        ORDER BY product_id, purchased_at DESC, purchase_id DESC
    )
    SELECT product_id, purchase_id, observation_id, purchased_at, price, qty, unit, store
    FROM priced
    WHERE purchased_at >= :start
       OR (product_id, purchase_id) IN (SELECT product_id, purchase_id FROM before)
    ORDER BY purchased_at, purchase_id, seq
    """
)

# Item lines of committed purchases in the period, each less the discounts attached to
# it: what its price was recorded at. Supplies and ignored lines are not groceries.
_SPENT_SQL = text(
    """
    SELECT COALESCE(written.merged_into, l.product_id) AS product_id,
           sum(GREATEST(l.line_total - COALESCE(d.amount, 0), 0)) AS spent
    FROM purchase pu
    JOIN purchase_line l ON l.purchase_id = pu.id AND l.removed_at IS NULL
    LEFT JOIN product written ON written.id = l.product_id
    LEFT JOIN (
        SELECT parent_line_id, sum(abs(line_total)) AS amount FROM purchase_line
        WHERE parent_line_id IS NOT NULL AND line_kind = 'discount' AND removed_at IS NULL
        GROUP BY parent_line_id
    ) d ON d.parent_line_id = l.id
    WHERE pu.status = 'committed' AND l.line_kind = 'item'
      AND l.resolution NOT IN ('supply', 'ignored')
      AND pu.purchased_at >= :start AND pu.purchased_at < :stop
    GROUP BY 1
    """
)

_INGREDIENTS_SQL = text(
    """
    SELECT p.id AS product_id, i.slug, i.name, parent.slug AS parent_slug,
           parent.name AS parent_name
    FROM product p
    JOIN ingredient i ON i.id = p.ingredient_id
    LEFT JOIN ingredient parent ON parent.id = i.parent_id
    """
)

_DETAILS_SQL = text(
    """
    SELECT p.id, p.name, p.brand, i.id AS ingredient_id, i.name AS ingredient_name
    FROM product p JOIN ingredient i ON i.id = p.ingredient_id
    WHERE p.id = ANY(CAST(:ids AS uuid[]))
    """
)

_PROMO_SQL = text(
    "SELECT id FROM price_observation WHERE is_promo AND id = ANY(CAST(:ids AS uuid[]))"
)

_STORES_SQL = text(
    """
    SELECT pu.id, vl.name AS location, v.name AS vendor
    FROM purchase pu JOIN vendor_location vl ON vl.id = pu.vendor_location_id
    JOIN vendor v ON v.id = vl.vendor_id
    WHERE pu.id = ANY(CAST(:ids AS uuid[]))
    """
)


@dataclass(frozen=True, slots=True)
class _Found:
    start: date
    end: date
    repeats: list[calc.Repeat]
    alcohol: frozenset[uuid.UUID]  # products
    alcohol_purchases: int


def _zone() -> ZoneInfo:
    return ZoneInfo(get_settings().household_timezone)


def _midnight(day: date) -> datetime:
    """When the household's day begins."""
    return datetime.combine(day, datetime.min.time(), _zone())


async def _alcohol(db: AsyncSession) -> frozenset[uuid.UUID]:
    """The products that are alcohol: their ingredient is, or is a kind of one that is."""
    return frozenset(
        r.product_id
        for r in await db.execute(_INGREDIENTS_SQL)
        if is_alcohol(r.slug, r.name)
        or (r.parent_slug is not None and is_alcohol(r.parent_slug, r.parent_name))
    )


def _today() -> date:
    return datetime.now(_zone()).date()


async def _find(db: AsyncSession, start: date | None = None) -> _Found:
    """The repeat purchases from ``start`` to today: the last 12 months by default."""
    zone = _zone()
    end = _today()
    if start is None:
        start = calc.months_before(end, calc.PERIOD_MONTHS) + timedelta(days=1)
    alcohol = await _alcohol(db)
    bought: list[calc.Bought] = []
    drinks: set[tuple[uuid.UUID, uuid.UUID]] = set()
    rows = await db.execute(_BOUGHT_SQL, {"start": _midnight(start)})
    for r in map(calc.Bought._make, rows):
        if r.product_id in alcohol:
            if start <= r.purchased_at.astimezone(zone).date() <= end:
                drinks.add((r.product_id, r.purchase_id))
            continue
        bought.append(r)
    return _Found(
        start=start,
        end=end,
        repeats=calc.repeats(bought, start, end, zone),
        alcohol=alcohol,
        alcohol_purchases=len(drinks),
    )


async def _coverage(db: AsyncSession, found: _Found) -> Decimal | None:
    """What the counted purchases cost, as a share of the period's grocery spending."""
    span = {"start": _midnight(found.start), "stop": _midnight(found.end + timedelta(days=1))}
    rows = await db.execute(_SPENT_SQL, span)
    spent = sum((r.spent for r in rows if r.product_id not in found.alcohol), Decimal(0))
    if spent <= 0:
        return None
    counted = sum((r.now.price for r in found.repeats if r.group in calc.COUNTED), Decimal(0))
    return (counted / spent).quantize(_FOUR, rounding=ROUND_HALF_EVEN)


def _money(value: Decimal | None) -> Decimal | None:
    return None if value is None else value.quantize(_FOUR, rounding=ROUND_HALF_EVEN)


def _side(
    p: calc.ProductPurchase, stores: dict[uuid.UUID, str], mass: str | None
) -> dict[str, Any]:
    shown = unit_display.shown(p.unit_price, p.base_unit, mass)
    return {
        "purchase_id": p.purchase_id,
        "purchased_at": p.purchased_at,
        "store_name": stores[p.purchase_id],
        "paid": _money(p.price),
        "qty": None if p.qty is None else p.qty.quantize(_FOUR).normalize(),
        "unit": None if p.qty is None else p.unit,
        "unit_price": shown.price if shown else None,
        "display_unit": shown.unit if shown else None,
    }


async def _out(db: AsyncSession, chosen: Sequence[calc.Repeat]) -> list[RepeatPurchase]:
    """The chosen repeat purchases with their names, stores, display prices and sales."""
    if not chosen:
        return []
    sides = [p for r in chosen for p in (r.now, r.last)]
    products = {
        r.id: r for r in await db.execute(_DETAILS_SQL, {"ids": [str(p.product_id) for p in sides]})
    }
    stores = {
        r.id: r.vendor if r.location == r.vendor else f"{r.vendor} — {r.location}"
        for r in await db.execute(_STORES_SQL, {"ids": [str(p.purchase_id) for p in sides]})
    }
    masses = await unit_display.mass_units(db, (p.ingredient_id for p in products.values()))
    observations = [o for p in sides for o in p.observation_ids]
    regular = await regular_prices(db, observations)
    promo = set((await db.scalars(_PROMO_SQL, {"ids": [str(o) for o in observations]})).all())

    def sale(p: calc.ProductPurchase) -> bool:
        return any(o in promo or o in regular for o in p.observation_ids)

    out = []
    for r in chosen:
        product = products[r.now.product_id]
        mass = masses.get(product.ingredient_id)
        out.append(
            RepeatPurchase(
                id=r.now.observation_ids[0],
                product=ChangeProduct(
                    id=product.id,
                    name=product.name,
                    brand=product.brand,
                    ingredient_id=product.ingredient_id,
                    ingredient_name=product.ingredient_name,
                ),
                group=r.group,
                now=ChangeSide(**_side(r.now, stores, mass)),
                last=ChangeSide(**_side(r.last, stores, mass)),
                effect=_money(r.effect),
                ratio=_money(r.ratio),
                same_store=r.same_store,
                sale_now=sale(r.now),
                sale_then=sale(r.last),
            )
        )
    return out


async def _cpi(db: AsyncSession, found: _Found, enough: bool) -> list[CpiArea] | None:
    """The CPI beside the total (2Y-2); None when it is off."""
    if not get_settings().enable_cpi:
        return None
    out = []
    for area in await cpi.stored(db):
        month, change = cpi_calc.published_change(area.index)
        moved = cpi_calc.yardstick(found.repeats, area.index, _zone()) if enough else None
        out.append(
            CpiArea(
                name=area.name,
                national=area.code == cpi_areas.NATIONAL,
                month=month,
                # To one place at once, as BLS prints it: rounding twice can differ.
                year_change=None if change is None else change.quantize(_ONE, ROUND_HALF_UP),
                compared_month=calc.months_before(month, 12),
                yardstick=_money(moved),
                retrieved_at=area.retrieved_at,
            )
        )
    return out


async def summary(db: AsyncSession) -> PriceChangesOut:
    found = await _find(db)
    counts = dict.fromkeys(("more", "same", "less", "check", "not_compared", "too_old"), 0)
    for r in found.repeats:
        counts[r.group] += 1
    whole = calc.total(found.repeats)
    enough = whole.counted >= calc.MIN_FOR_TOTALS

    def store(same: bool) -> StoreChanges:
        part = calc.total(r for r in found.repeats if r.same_store is same)
        return StoreChanges(
            more=part.more,
            same=part.same,
            less=part.less,
            effect=_money(part.effect) if enough else None,
        )

    return PriceChangesOut(
        period=ChangePeriod(from_=found.start, to=found.end),
        counts=ChangeCounts(**counts, alcohol=found.alcohol_purchases),
        total=ChangeTotal(
            effect=_money(whole.effect),
            cost_last_time=_money(whole.cost_last_time),
            percent=None if whole.percent is None else whole.percent.quantize(_TWO),
        )
        if enough
        else None,
        min_for_totals=calc.MIN_FOR_TOTALS,
        by_store=ByStore(same_store=store(True), other_store=store(False)),
        coverage=await _coverage(db, found),
        movers=await _out(db, calc.movers(found.repeats)),
        cpi=await _cpi(db, found, enough),
    )


async def trend(db: AsyncSession) -> PriceChangeTrend:
    """How many repeat purchases cost more, the same and less, by calendar quarter (2Y-3)."""
    found = await _find(db, calc.quarter_starts(_today())[0])
    quarters = calc.by_quarter(found.repeats, found.end, _zone())
    return PriceChangeTrend(
        quarters=[
            ChangeQuarter(from_=q.start, to=q.end, more=q.more, same=q.same, less=q.less)
            for q in quarters
        ],
        min_for_bar=calc.MIN_FOR_BAR,
    )


async def items(
    db: AsyncSession,
    *,
    group: ListedGroup | None = None,
    store: StoreFilter | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> RepeatPurchaseList:
    """The repeat purchases behind the numbers, newest first; those too old aren't listed."""
    after = decode_keyset(cursor)
    found = await _find(db)
    chosen = [
        r
        for r in found.repeats
        if r.group != "too_old"
        and (group is None or r.group == group)
        and (store is None or r.same_store is (store == "same"))
        and (after is None or _position(r) < after)
    ]
    page = chosen[:limit]
    more = len(chosen) > limit
    return RepeatPurchaseList(
        items=await _out(db, page),
        next_cursor=encode_keyset(*_position(page[-1])) if more else None,
    )


async def last_week(db: AsyncSession) -> LastWeek:
    """What rose most among last week's purchases, Monday to Sunday, so that it stays the
    same all this week. Only at the same store, for something also bought in the year
    before (#592's rule), and not when the earlier price was a sale's."""
    zone = _zone()
    monday = weekly.week_of(_today())
    week = monday - timedelta(days=7)
    found = await _find(db, week)
    often = weekly.year_before(monday)
    rises = [
        r
        for r in found.repeats
        if r.group == "more"
        and r.same_store
        and r.now.purchased_at.astimezone(zone).date() < monday
        and r.last.purchased_at.astimezone(zone).date() >= often
    ]
    rises.sort(key=lambda r: (-(r.effect or Decimal(0)), _position(r)))
    shown = await _out(db, rises)
    return LastWeek(week=week, rise=next((r for r in shown if not r.sale_then), None))


def _position(r: calc.Repeat) -> tuple[str, uuid.UUID]:
    """``calc.order_key`` as a cursor carries it: UTC text of one width sorts as time does."""
    at, first = calc.order_key(r)
    return at.astimezone(UTC).isoformat(timespec="microseconds"), first
