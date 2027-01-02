"""The posted prices waiting on a person (04, 2N; PR2), each beside what its page
posted before, and grouped by product and vendor so the ordinary ones can be recorded
in one step (#591). Recording and deciding one stays in app.services.lookups.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import AppUser, ListingPriceChange, Product, VendorListing
from app.services import lookups

log = logging.getLogger(__name__)


async def pending(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await db.execute(
        text(
            """
            SELECT c.id, c.amount, c.qty, c.unit, c.is_promo, c.seen_at, c.created_at,
                   l.id AS listing_id, l.title, l.canonical_url,
                   p.id AS product_id, p.name AS product_name, p.brand AS product_brand,
                   v.id AS vendor_id, v.name AS vendor_name,
                   was.price AS was_amount, was.qty AS was_qty, was.unit AS was_unit
            FROM listing_price_change c
            JOIN vendor_listing l ON l.id = c.listing_id
            JOIN product p ON p.id = l.product_id
            JOIN vendor v ON v.id = l.vendor_id
            -- What the page posted before: the change is only worth deciding beside it.
            LEFT JOIN LATERAL (
                SELECT o.price, o.qty, o.unit FROM price_observation o
                WHERE o.listing_id = l.id
                  AND NOT EXISTS (SELECT 1 FROM price_observation_void x
                                  WHERE x.observation_id = o.id)
                ORDER BY o.observed_at DESC, o.created_at DESC LIMIT 1
            ) was ON true
            WHERE c.status = 'pending'
            ORDER BY c.created_at, c.id
            """
        )
    )
    return [dict(r) for r in rows.mappings()]


# A price this many times the last recorded one, or fewer than one over it, is worth a
# look; exactly that many is still ordinary. As a fraction, so nothing is rounded.
_FAR = (3, 2)
# What each change says for itself; the rest is its row's.
_SEEN = ("id", "amount", "qty", "unit", "is_promo", "seen_at")


def reasons(
    change: dict[str, Any], was: tuple[Decimal, Decimal, str] | None, has_store: bool
) -> list[str]:
    """Why a person should look at this change by itself; none for an ordinary one."""
    out = []
    if was is None:
        out.append("no_earlier_price")
    elif was[2] != change["unit"]:
        out.append("different_unit")
    else:
        # Per one of the unit, multiplied across: amount/qty against was/was_qty.
        now, before = change["amount"] * was[1], was[0] * change["qty"]
        if now * _FAR[1] > before * _FAR[0]:
            out.append("much_higher")
        elif before * _FAR[1] > now * _FAR[0]:
            out.append("much_lower")
    if not has_store:
        out.append("no_store")
    return out


def price_changed(change: dict[str, Any], was: tuple[Decimal, Decimal, str] | None) -> bool:
    """Whether the price itself moved: an unchanged one differs only in being on sale."""
    return was is None or (change["amount"], change["qty"], change["unit"]) != was


async def rows(db: AsyncSession) -> list[dict[str, Any]]:
    """One row per product and vendor: the last recorded posted price, each change seen
    since, oldest first, and the store they would be recorded at."""
    found = await db.execute(
        text(
            """
            SELECT c.id, c.amount, c.qty, c.unit, c.is_promo, c.seen_at, c.created_at,
                   l.canonical_url, p.id AS product_id, p.name AS product_name,
                   p.brand AS product_brand, v.id AS vendor_id, v.name AS vendor_name,
                   was.price AS was_amount, was.qty AS was_qty, was.unit AS was_unit,
                   was.is_promo AS was_promo, was.observed_at AS was_at,
                   store.id AS vendor_location_id
            FROM listing_price_change c
            JOIN vendor_listing l ON l.id = c.listing_id
            JOIN product p ON p.id = l.product_id
            JOIN vendor v ON v.id = l.vendor_id
            LEFT JOIN LATERAL (
                SELECT o.price, o.qty, o.unit, o.is_promo, o.observed_at
                FROM price_observation o
                JOIN vendor_listing ol ON ol.id = o.listing_id
                WHERE ol.product_id = l.product_id AND ol.vendor_id = l.vendor_id
                  AND NOT EXISTS (SELECT 1 FROM price_observation_void x
                                  WHERE x.observation_id = o.id)
                ORDER BY o.observed_at DESC, o.created_at DESC LIMIT 1
            ) was ON true
            -- The store last bought from, as lookups records one when none is named.
            LEFT JOIN LATERAL (
                SELECT vl.id FROM purchase b
                JOIN vendor_location vl ON vl.id = b.vendor_location_id
                WHERE vl.vendor_id = v.id AND vl.active AND b.status = 'committed'
                ORDER BY b.purchased_at DESC LIMIT 1
            ) store ON true
            WHERE c.status = 'pending'
            ORDER BY c.seen_at, c.created_at, c.id
            """
        )
    )
    out: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}
    for r in found.mappings():
        row = out.setdefault(
            (r["product_id"], r["vendor_id"]),
            {k: v for k, v in r.items() if k not in _SEEN}
            | {"changes": [], "reasons": [], "price_changed": False},
        )
        row["created_at"] = min(row["created_at"], r["created_at"])
        row["canonical_url"] = r["canonical_url"]  # the page seen last
        row["changes"].append({k: r[k] for k in _SEEN})
        was = (r["was_amount"], r["was_qty"], r["was_unit"]) if r["was_unit"] else None
        row["price_changed"] = row["price_changed"] or price_changed(dict(r), was)
        for reason in reasons(dict(r), was, r["vendor_location_id"] is not None):
            if reason not in row["reasons"]:
                row["reasons"].append(reason)
    return sorted(out.values(), key=lambda r: (r["vendor_name"], r["product_name"].lower()))


@dataclass
class Decided:
    decided: int = 0
    skipped: list[dict[str, Any]] = field(default_factory=list)


async def decide_many(
    db: AsyncSession,
    user: AppUser,
    stores: dict[uuid.UUID, uuid.UUID | None],
    *,
    accept: bool,
) -> Decided:
    """Record or reject exactly these changes, oldest first, each by itself: one that
    can't be is named and the rest go on. ``stores`` maps each change to its store.

    Each is decided under its own row lock, so two people at once, or a repeated
    request, decide it once and the later one hears that it was already decided."""
    found = await db.execute(
        select(ListingPriceChange.id, Product.name)
        .join(VendorListing, VendorListing.id == ListingPriceChange.listing_id)
        .join(Product, Product.id == VendorListing.product_id)
        .where(ListingPriceChange.id.in_(stores))
        .order_by(ListingPriceChange.seen_at, ListingPriceChange.created_at)
    )
    named = dict(found.tuples().all())
    out = Decided()
    for change_id in [*named, *(i for i in stores if i not in named)]:
        try:
            if change_id not in named:
                raise ApiError(404, "not_found", "No such price change.")
            await lookups.decide_price_change(
                db, user, change_id, accept=accept, vendor_location_id=stores[change_id]
            )
            out.decided += 1
        except (ApiError, DBAPIError) as exc:
            if isinstance(exc, ApiError):
                code, message = exc.code, exc.message
            elif exc.connection_invalidated:
                raise  # the database went away: nothing after this one could be recorded
            else:
                # Such as a price too large per unit to store. Only this one is left out.
                log.warning("posted_prices.not_recorded", extra={"change": str(change_id)})
                code, message = "not_recordable", "This price can't be stored as it was read."
            await db.rollback()
            await db.refresh(user)
            out.skipped.append(
                {
                    "id": change_id,
                    "product_name": named.get(change_id),
                    "code": code,
                    "message": message,
                }
            )
    return out
