"""Read models for the price book (Phase 2E): history, offers, comparison, panels."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.schemas.pricebook_views import BrandScope, OrganicScope
from app.services import compare_units, regular_prices, supplies, unit_display


def stale_after_days() -> int:
    """Days after which a price is marked stale. Prices never expire; the mark
    only says an old price may not be today's, the same for every ingredient."""
    return get_settings().stale_after_days


_STALE_SQL = "CAST(:stale_after_days AS integer)"


def _params(**extra: Any) -> dict[str, Any]:
    return {
        "stale_after_days": stale_after_days(),
        "now": datetime.now(UTC),
        **extra,
    }


_CELL_KEYS = (
    "product_id",
    "kind_name",
    "product_name",
    "brand",
    "brand_tier",
    "brand_family_name",
    "is_store_brand",
    "organic",
    "quality_rating",
    "location_id",
    "location_name",
    "observation_id",
    "observed_at",
    "is_promo",
    "norm_unit_price",
    "norm_unit",
    "display_unit_price",
    "display_unit",
    "regular_price",
    "regular_display_unit_price",
    "stale",
)


def _row(r) -> dict[str, Any]:
    return dict(r)


def _view(name: str, include_posted: bool) -> str:
    """A price-book view, or its ``_all`` twin that also holds posted prices (2L).

    Posted prices (``source = listing``) are out of the default views; only the
    "Include posted prices" filter reads the ``_all`` chain.
    """
    return f"{name}_all" if include_posted else name


def _offers_of(view: str, products: str) -> str:
    """``view``, narrowed to the products that the subquery ``products`` selects.

    The offer views keep the latest price per product and place with ``DISTINCT ON``, and a
    join can't narrow that: every price ever recorded would be read and sorted first, once
    per product in the worst plans (issue 621). A condition on ``product_id`` itself does
    reach the prices, and as an array the subquery runs once.
    """
    return f"(SELECT * FROM {view} WHERE product_id = ANY(ARRAY({products})))"  # noqa: S608


_PRODUCTS_OF_ONE = "SELECT id FROM product WHERE active AND ingredient_id = CAST(:iid AS uuid)"

# An ingredient's own products and its kinds' (#525).
_PRODUCTS_OF_MANY = """
    SELECT p.id FROM product p JOIN ingredient i ON i.id = p.ingredient_id
    WHERE p.active AND (i.id = ANY(CAST(:ids AS uuid[])) OR i.parent_id = ANY(CAST(:ids AS uuid[])))
"""


async def product_history(
    db: AsyncSession, product_id: uuid.UUID, *, include_posted: bool = False
) -> dict[str, Any]:
    """Every current observation of a product, plus the latest at each location with its age."""
    current = _view("price_current", include_posted)
    latest_view = _view("offer_latest", include_posted)
    points = await db.execute(
        text(
            f"""
            SELECT pc.observation_id, pc.observed_at, pc.price, pc.qty, pc.unit, pc.is_promo,
                   pc.source, pc.norm_unit_price, pc.norm_unit, pc.norm_status,
                   vl.id AS location_id, vl.name AS location_name,
                   v.id AS vendor_id, v.name AS vendor_name, v.price_scope,
                   CASE WHEN v.price_scope = 'chain' THEN v.id::text ELSE vl.id::text END AS series
            FROM {current} pc
            JOIN vendor_location vl ON vl.id = pc.vendor_location_id
            JOIN vendor v ON v.id = vl.vendor_id
            WHERE pc.product_id = CAST(:pid AS uuid)
            ORDER BY pc.observed_at, pc.observation_id
            """  # noqa: S608
        ),
        {"pid": product_id},
    )
    latest = await db.execute(
        text(
            f"""
            SELECT ol.applies_to_location_id AS location_id, vl.name AS location_name,
                   v.id AS vendor_id, v.name AS vendor_name, v.price_scope,
                   ol.observation_id, ol.observed_at, ol.price, ol.qty, ol.unit, ol.is_promo,
                   ol.norm_unit_price, ol.norm_unit, ol.norm_status,
                   EXTRACT(EPOCH FROM (CAST(:now AS timestamptz) - ol.observed_at)) / 86400
                       AS age_days,
                   (CAST(:now AS timestamptz) - ol.observed_at)
                       > make_interval(days => {_STALE_SQL}) AS stale
            FROM {latest_view} ol
            JOIN vendor_location vl ON vl.id = ol.applies_to_location_id
            JOIN vendor v ON v.id = vl.vendor_id
            JOIN product p ON p.id = ol.product_id
            JOIN ingredient i ON i.id = p.ingredient_id
            WHERE ol.product_id = CAST(:pid AS uuid)
            ORDER BY ol.observed_at DESC
            """  # noqa: S608
        ),
        _params(pid=product_id),
    )
    mass = await _mass_for_product(db, product_id)
    point_rows = [unit_display.decorate(_row(r), mass) for r in points.mappings()]
    latest_rows = [unit_display.decorate(_row(r), mass) for r in latest.mappings()]
    await regular_prices.annotate(db, [*point_rows, *latest_rows], lambda _: mass)
    return {"points": point_rows, "latest": latest_rows}


# One point per day (the household's day), the cheapest that day with its product
# and vendor, so a year of frequent prices is at most 366 points. The range is
# taken over every price in the window, not just the daily points.
_INGREDIENT_HISTORY_SQL = """
    WITH window_prices AS (
        SELECT pc.observation_id, pc.observed_at, pc.norm_unit_price, pc.norm_unit, pc.is_promo,
               pc.source, p.id AS product_id, p.name AS product_name,
               vl.id AS location_id, v.id AS vendor_id, v.name AS vendor_name,
               (pc.observed_at AT TIME ZONE CAST(:tz AS text))::date AS day
        FROM {current} pc
        JOIN product p ON p.id = pc.product_id AND p.active
        JOIN vendor_location vl ON vl.id = pc.vendor_location_id
        JOIN vendor v ON v.id = vl.vendor_id
        LEFT JOIN purchase_line pl ON pl.id = pc.purchase_line_id
        LEFT JOIN purchase pu ON pu.id = pl.purchase_id
        WHERE p.ingredient_id = CAST(:iid AS uuid)
          AND pc.observed_at >= CAST(:since AS timestamptz)
          AND pc.norm_unit_price IS NOT NULL
          AND pc.norm_unit = CAST(:unit AS text)
          AND (pc.purchase_line_id IS NULL OR pu.status = 'committed')
    ),
    price_range AS (
        SELECT min(norm_unit_price) AS low, max(norm_unit_price) AS high FROM window_prices
    )
    SELECT DISTINCT ON (w.day) w.*, r.low, r.high
    FROM window_prices w CROSS JOIN price_range r
    ORDER BY w.day, w.norm_unit_price, w.observed_at, w.observation_id
"""

_RANGE_KEYS = ("day", "low", "high")

# Keep all offers, or only the products marked organic, or only those that are not.
_ORGANIC_SQL = (
    "(CAST(:organic_scope AS text) = 'all' OR (CAST(:organic_scope AS text) = 'organic')"
    " = coalesce((p.attributes->>'organic')::boolean, false))"
)


async def ingredient_history(
    db: AsyncSession, ingredient_id: uuid.UUID, days: int, *, include_posted: bool = False
) -> dict[str, Any]:
    """Normalized unit prices of an ingredient's active products over the last ``days``.

    Voided observations are already gone from ``price_current``. A price that
    can't be compared has no normalized value and is left out (G8). Only shelf
    prices and committed purchases count: a draft or reopened purchase is not
    settled yet, and its prices may still change.
    """
    since = datetime.now(UTC) - timedelta(days=days)
    sql = text(_INGREDIENT_HISTORY_SQL.format(current=_view("price_current", include_posted)))
    params = {"iid": ingredient_id, "since": since, "tz": get_settings().household_timezone}
    # One unit per chart: the canonical unit's prices, else the per-bunch ones (issue 371).
    rows: list = []
    for unit in await compare_units.units_of(db, ingredient_id):
        rows = list((await db.execute(sql, {**params, "unit": unit})).mappings())
        if rows:
            break
    mass = (await unit_display.mass_units(db, [ingredient_id])).get(ingredient_id)
    points = [
        unit_display.decorate({k: v for k, v in r.items() if k not in _RANGE_KEYS}, mass)
        for r in rows
    ]
    await regular_prices.annotate(db, points, lambda _: mass)
    unit = rows[0]["norm_unit"] if rows else None
    low = unit_display.shown(rows[0]["low"], unit, mass) if rows else None
    high = unit_display.shown(rows[0]["high"], unit, mass) if rows else None
    return {
        "days": days,
        "points": points,
        "low": rows[0]["low"] if rows else None,
        "high": rows[0]["high"] if rows else None,
        "display_low": low.price if low else None,
        "display_high": high.price if high else None,
        "display_unit": low.unit if low else None,
    }


async def ingredient_offers(
    db: AsyncSession,
    ingredient_id: uuid.UUID,
    *,
    min_quality: int | None = None,
    exclude_stale: bool = False,
    exclude_promo: bool = False,
    include_posted: bool = False,
    brand_scope: BrandScope = "all",
    organic_scope: OrganicScope = "all",
) -> list[dict[str, Any]]:
    """An ingredient's latest offers, cheapest first. `brand_scope` keeps all, only
    store brands, or only national and unknown brands (16, 2R-3); `organic_scope`
    all, only organic or only conventional."""
    view = _view("offer_latest_regular" if exclude_promo else "offer_latest", include_posted)
    rows = await db.execute(
        text(
            f"""
            SELECT ol.product_id, p.name AS product_name, p.brand, p.quality_rating,
                   b.tier AS brand_tier, bf.name AS brand_family_name,
                   (b.id IS NOT NULL) AS is_store_brand,
                   coalesce((p.attributes->>'organic')::boolean, false) AS organic,
                   p.pack_qty, p.pack_unit,
                   ol.applies_to_location_id AS location_id, vl.name AS location_name,
                   v.id AS vendor_id, v.name AS vendor_name, v.price_scope,
                   ol.observation_id, ol.observed_at, ol.price, ol.qty, ol.unit, ol.is_promo,
                   ol.norm_unit_price, ol.norm_unit, ol.norm_status,
                   EXTRACT(EPOCH FROM (CAST(:now AS timestamptz) - ol.observed_at)) / 86400
                       AS age_days,
                   (CAST(:now AS timestamptz) - ol.observed_at)
                       > make_interval(days => {_STALE_SQL}) AS stale
            FROM {_offers_of(view, _PRODUCTS_OF_ONE)} ol
            JOIN product p ON p.id = ol.product_id AND p.active
            JOIN ingredient i ON i.id = p.ingredient_id
            JOIN vendor_location vl ON vl.id = ol.applies_to_location_id
            JOIN vendor v ON v.id = vl.vendor_id
            LEFT JOIN brand b ON b.id = p.brand_id
            LEFT JOIN brand_family bf ON bf.id = b.family_id
            WHERE p.ingredient_id = CAST(:iid AS uuid)
              AND (CAST(:min_quality AS integer) IS NULL OR coalesce(p.quality_rating, 0) >=
                  CAST(:min_quality AS integer))
              AND (CAST(:brand_scope AS text) = 'all'
                   OR (CAST(:brand_scope AS text) = 'store') = (p.brand_id IS NOT NULL))
              AND {_ORGANIC_SQL}
            ORDER BY (ol.norm_unit_price IS NULL), (ol.norm_unit IS DISTINCT FROM i.canonical_unit),
                     ol.norm_unit_price, ol.observed_at DESC,
                     p.name, vl.name, ol.product_id, ol.applies_to_location_id
            """  # noqa: S608
        ),
        _params(
            iid=ingredient_id,
            min_quality=min_quality,
            brand_scope=brand_scope,
            organic_scope=organic_scope,
        ),
    )
    mass = (await unit_display.mass_units(db, [ingredient_id])).get(ingredient_id)
    out = [unit_display.decorate(_row(r), mass) for r in rows.mappings()]
    await regular_prices.annotate(db, out, lambda _: mass)
    if exclude_stale:
        out = [r for r in out if not r["stale"]]
    return out


async def compare(
    db: AsyncSession,
    ingredient_ids: list[uuid.UUID],
    *,
    min_quality: int | None = None,
    exclude_stale: bool = False,
    exclude_promo: bool = False,
    include_posted: bool = False,
    brand_scope: BrandScope = "all",
    organic_scope: OrganicScope = "all",
    home_base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Vendors as columns, ingredients as rows, best qualifying normalized price per cell.

    A vendor with no price for an ingredient's own products shows the best of its
    kinds', named by ``kind_name``: a bourbon, for whiskey (#525).

    ``home_base_id`` restricts the offers to prices applying at that kitchen's
    locations (17, 4A, ruling L3); unset, every location counts, as before.
    """
    if not ingredient_ids:
        return {"vendors": [], "rows": []}
    view = _view("offer_latest_regular" if exclude_promo else "offer_latest", include_posted)
    rows = await db.execute(
        text(
            f"""
            WITH offers AS (
                SELECT asked.id AS ingredient_id, asked.canonical_unit,
                       CASE WHEN i.id <> asked.id THEN i.name END AS kind_name,
                       v.id AS vendor_id, v.name AS vendor_name,
                       ol.product_id, p.name AS product_name, p.brand, p.quality_rating,
                       b.tier AS brand_tier, bf.name AS brand_family_name,
                   (b.id IS NOT NULL) AS is_store_brand,
                   coalesce((p.attributes->>'organic')::boolean, false) AS organic,
                       ol.applies_to_location_id AS location_id, vl.name AS location_name,
                       ol.observation_id, ol.observed_at, ol.is_promo,
                       ol.norm_unit_price, ol.norm_unit,
                       (CAST(:now AS timestamptz) - ol.observed_at)
                           > make_interval(days => {_STALE_SQL}) AS stale
                FROM {_offers_of(view, _PRODUCTS_OF_MANY)} ol
                JOIN product p ON p.id = ol.product_id AND p.active
                JOIN ingredient i ON i.id = p.ingredient_id
                JOIN ingredient asked ON asked.id IN (i.id, i.parent_id)
                    AND asked.canonical_unit = i.canonical_unit
                JOIN vendor_location vl ON vl.id = ol.applies_to_location_id
                JOIN vendor v ON v.id = vl.vendor_id
                LEFT JOIN brand b ON b.id = p.brand_id
                LEFT JOIN brand_family bf ON bf.id = b.family_id
                WHERE asked.id = ANY(CAST(:ids AS uuid[])) AND ol.norm_unit_price IS NOT NULL
                  AND (CAST(:brand_scope AS text) = 'all'
                       OR (CAST(:brand_scope AS text) = 'store') = (p.brand_id IS NOT NULL))
                  AND {_ORGANIC_SQL}
                  AND (CAST(:min_quality AS integer) IS NULL OR coalesce(p.quality_rating, 0) >=
                      CAST(:min_quality AS integer))
                  AND (NOT CAST(:exclude_stale AS boolean) OR NOT (
                        (CAST(:now AS timestamptz) - ol.observed_at)
                            > make_interval(days => {_STALE_SQL})))
                  AND (CAST(:home_base_id AS uuid) IS NULL
                       OR vl.home_base_id = CAST(:home_base_id AS uuid))
            )
            SELECT DISTINCT ON (ingredient_id, vendor_id) *
            FROM offers
            ORDER BY ingredient_id, vendor_id, (kind_name IS NOT NULL),
                     (norm_unit <> canonical_unit), norm_unit_price, observed_at DESC,
                     product_name, location_name, product_id, location_id
            """  # noqa: S608
        ),
        _params(
            ids=list(ingredient_ids),
            min_quality=min_quality,
            exclude_stale=exclude_stale,
            brand_scope=brand_scope,
            organic_scope=organic_scope,
            home_base_id=home_base_id,
        ),
    )
    masses = await unit_display.mass_units(db, ingredient_ids)
    cells = [
        unit_display.decorate(_row(r), masses.get(r["ingredient_id"])) for r in rows.mappings()
    ]
    # Cheapest below stays on what was paid; the regular price is only shown (issue 381).
    await regular_prices.annotate(db, cells, lambda c: masses.get(c["ingredient_id"]))
    vendors: dict[uuid.UUID, str] = {}
    for c in cells:
        vendors.setdefault(c["vendor_id"], c["vendor_name"])
    names = await db.execute(
        text(
            "SELECT id, name, canonical_unit FROM ingredient WHERE id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"ids": list(ingredient_ids)},
    )
    ingredient_rows = {r["id"]: dict(r) for r in names.mappings()}
    out_rows = []
    for iid in ingredient_ids:
        info = ingredient_rows.get(iid)
        if info is None:
            continue
        mine = [c for c in cells if c["ingredient_id"] == iid]
        # Cheapest among prices in the same unit: per bunch against per bunch (issue 371).
        best = compare_units.cheapest_by_unit(mine)
        out_rows.append(
            {
                "ingredient_id": iid,
                "ingredient_name": info["name"],
                "canonical_unit": info["canonical_unit"],
                "cells": {
                    str(c["vendor_id"]): {
                        **{k: c[k] for k in _CELL_KEYS},
                        "cheapest": best.get(c["norm_unit"]) == c["norm_unit_price"],
                    }
                    for c in mine
                },
            }
        )
    return {
        "vendors": [{"id": vid, "name": name} for vid, name in vendors.items()],
        "rows": out_rows,
    }


async def location_panel(
    db: AsyncSession, location_id: uuid.UUID, days: int = 30, *, include_posted: bool = False
) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    visit = await db.execute(
        text(
            """
            SELECT max(purchased_at) AS last_visit,
                   coalesce(
                       sum(total) FILTER (WHERE purchased_at >= CAST(:since AS timestamptz)), 0
                   ) AS spend,
                   count(*) FILTER (WHERE purchased_at >= CAST(:since AS timestamptz)) AS visits
            FROM purchase WHERE vendor_location_id = CAST(:lid AS uuid) AND status = 'committed'
            """
        ),
        {"lid": location_id, "since": since},
    )
    summary = dict(visit.mappings().one())
    recent = await db.execute(
        text(
            f"""
            SELECT pc.observation_id, pc.observed_at, pc.price, pc.qty, pc.unit, pc.is_promo,
                   pc.norm_unit_price, pc.norm_unit, pc.norm_status,
                   p.id AS product_id, p.name AS product_name, p.brand
            FROM {_view("price_current", include_posted)} pc
            JOIN product p ON p.id = pc.product_id
            WHERE pc.vendor_location_id = CAST(:lid AS uuid)
            ORDER BY pc.observed_at DESC, pc.observation_id DESC
            LIMIT 12
            """  # noqa: S608
        ),
        {"lid": location_id},
    )
    return {
        "last_visit": summary["last_visit"],
        "spend": Decimal(str(summary["spend"])),
        "supply_spend": await supplies.supply_spend(db, location_id, since),
        "visits": int(summary["visits"]),
        "period_days": days,
        "recent": await unit_display.decorate_by_product(db, [_row(r) for r in recent.mappings()]),
    }


async def cheapest_by_location(
    db: AsyncSession,
    ingredient_id: uuid.UUID,
    *,
    min_quality: int | None = None,
    exclude_stale: bool = False,
    include_posted: bool = False,
) -> list[dict[str, Any]]:
    """Per active location, the best qualifying normalized price for an ingredient."""
    view = _view("offer_latest", include_posted)
    rows = await db.execute(
        text(
            f"""
            WITH offers AS (
                SELECT ol.applies_to_location_id AS location_id, vl.name AS location_name,
                       vl.lat, vl.lon, v.id AS vendor_id, v.name AS vendor_name, v.kind,
                       ol.product_id, p.name AS product_name, p.quality_rating,
                       ol.observation_id, ol.observed_at, ol.is_promo,
                       ol.norm_unit_price, ol.norm_unit, i.canonical_unit,
                       (CAST(:now AS timestamptz) - ol.observed_at)
                           > make_interval(days => {_STALE_SQL}) AS stale
                FROM {_offers_of(view, _PRODUCTS_OF_ONE)} ol
                JOIN product p ON p.id = ol.product_id AND p.active
                JOIN ingredient i ON i.id = p.ingredient_id
                JOIN (
                    SELECT vl.id, vl.name, vl.vendor_id, pl.lat, pl.lon
                    FROM vendor_location vl JOIN place pl ON pl.id = vl.place_id
                    WHERE vl.active
                ) vl ON vl.id = ol.applies_to_location_id
                JOIN vendor v ON v.id = vl.vendor_id
                WHERE p.ingredient_id = CAST(:iid AS uuid) AND ol.norm_unit_price IS NOT NULL
                  AND (CAST(:min_quality AS integer) IS NULL OR coalesce(p.quality_rating, 0) >=
                      CAST(:min_quality AS integer))
            )
            SELECT DISTINCT ON (location_id) * FROM offers
            WHERE NOT CAST(:exclude_stale AS boolean) OR NOT stale
            ORDER BY location_id, (norm_unit <> canonical_unit), norm_unit_price, observed_at DESC,
                     product_name, product_id
            """  # noqa: S608
        ),
        _params(iid=ingredient_id, min_quality=min_quality, exclude_stale=exclude_stale),
    )
    mass = (await unit_display.mass_units(db, [ingredient_id])).get(ingredient_id)
    # The map ranks one unit: the canonical unit's prices, else the per-bunch ones.
    found = compare_units.one_unit([_row(r) for r in rows.mappings()])
    return [
        unit_display.decorate({k: v for k, v in r.items() if k != "canonical_unit"}, mass)
        for r in found
    ]


async def _mass_for_product(db: AsyncSession, product_id: uuid.UUID) -> str | None:
    """The weight unit a product's prices read in: its ingredient's (issue 245)."""
    ingredient_of = await unit_display.ingredient_of_products(db, [product_id])
    masses = await unit_display.mass_units(db, ingredient_of.values())
    return masses.get(ingredient_of.get(product_id))
