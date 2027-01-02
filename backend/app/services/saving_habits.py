"""The savings wordings a store has always printed for information (issue 654).

Read from the household's own committed receipts each time and never stored, so
a correction there counts at once. Per vendor and per wording, because neither
is enough alone: two stores use the same words for opposite things, and one
store can print a notice under one wording and money off under another.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Purchase
from app.models.geo import VendorLocation

# How many committed receipts must agree before a wording's meaning is taken as known.
MIN_RECEIPTS = 3
# Receipts whose lines match no printed total. One with no total read takes the sum
# of its lines as its total, so it agrees with itself and proves nothing.
UNPROVEN = ("reconcile_mismatch", "total_mismatch", "total_missing")

# Every receipt must agree: one on which the wording came off the price leaves it
# unknown. Only receipts that add up to a total they print count towards the minimum.
_SQL = text(
    """
    SELECT l.raw_text_norm
    FROM purchase_line l
    JOIN purchase p ON p.id = l.purchase_id
    JOIN vendor_location vl ON vl.id = p.vendor_location_id
    WHERE vl.vendor_id = :vendor AND p.status = 'committed' AND p.source = 'receipt'
      AND l.line_kind = 'discount' AND l.removed_at IS NULL AND l.raw_text_norm <> ''
      AND (l.line_total <> 0 OR l.in_price_amount > 0)
    GROUP BY l.raw_text_norm
    HAVING bool_and(l.line_total = 0)
       AND count(DISTINCT p.id) FILTER (
               WHERE NOT p.flags && CAST(:unproven AS varchar[])
           ) >= :least
    """
)


async def in_price_wordings(db: AsyncSession, vendor_id: uuid.UUID | None) -> frozenset[str]:
    """The normalized savings wordings that always meant "already in the price" there."""
    if vendor_id is None:
        return frozenset()
    found = await db.execute(
        _SQL, {"vendor": vendor_id, "least": MIN_RECEIPTS, "unproven": list(UNPROVEN)}
    )
    return frozenset(found.scalars())


async def for_purchase(
    db: AsyncSession, purchase: Purchase, fill: dict[str, Any] | None = None
) -> frozenset[str]:
    """The wordings known for a purchase's store, or for the one a re-read would give it."""
    location = purchase.vendor_location
    if location is None and fill and fill.get("vendor_location_id"):
        location = await db.get(VendorLocation, uuid.UUID(fill["vendor_location_id"]))
    return await in_price_wordings(db, None if location is None else location.vendor_id)
