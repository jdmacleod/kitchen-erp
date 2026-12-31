"""Another purchase that may be the same receipt, photographed twice (04, 2H; #602).

The same file uploaded twice is caught by its hash (``services/ingest.py``). A second
photo of the same paper is read again, and committing both would count every price
twice. So a purchase in review names any other with the same store, household date and
total. It only warns: two real trips can match, and a person says which it is.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.models import AppUser, Purchase, PurchaseDistinctPair

# A date or total the scan didn't give is a stand-in (review asks for it), so a
# purchase still missing either matches nothing.
_MATCHES = """
    SELECT o.id, o.purchased_at, o.status, o.source
    FROM purchase p
    JOIN purchase o ON o.vendor_location_id = p.vendor_location_id AND o.total = p.total
         AND o.id <> p.id
         AND CAST(o.purchased_at AT TIME ZONE :tz AS date)
             = CAST(p.purchased_at AT TIME ZONE :tz AS date)
    WHERE p.id = :id AND p.status IN ('draft', 'reviewed') AND o.status <> 'voided'
      AND NOT p.flags && ARRAY['purchased_at_missing', 'total_missing']::varchar[]
      AND NOT o.flags && ARRAY['purchased_at_missing', 'total_missing']::varchar[]
      AND NOT EXISTS (
          SELECT 1 FROM purchase_distinct_pair d
          WHERE d.purchase_a = least(p.id, o.id) AND d.purchase_b = greatest(p.id, o.id)
      )
    ORDER BY o.purchased_at, o.id
"""


async def _known(db: AsyncSession, purchase_id: uuid.UUID) -> None:
    if await db.get(Purchase, purchase_id) is None:
        raise ApiError(404, "not_found", "No such purchase.")


async def matches(db: AsyncSession, purchase_id: uuid.UUID) -> list[dict[str, Any]]:
    """The purchases this one may be a second reading of, earliest first."""
    await _known(db, purchase_id)
    rows = await db.execute(
        text(_MATCHES), {"id": purchase_id, "tz": get_settings().household_timezone}
    )
    return [dict(r) for r in rows.mappings()]


async def not_the_same(
    db: AsyncSession, user: AppUser, purchase_id: uuid.UUID, other_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Remember that these are two receipts; returns what is still matched."""
    if purchase_id == other_id:
        raise ApiError(422, "same_purchase", "A purchase can't be told apart from itself.")
    await _known(db, purchase_id)
    await _known(db, other_id)
    a, b = sorted((purchase_id, other_id))
    await db.execute(
        insert(PurchaseDistinctPair)
        .values(purchase_a=a, purchase_b=b, decided_by=user.id)
        .on_conflict_do_nothing()
    )
    await db.commit()
    return await matches(db, purchase_id)
