"""Transcribe again: what it fills in, and the last that closed (04, 2S; issue 491).

A receipt still read only in part says it was tried, and how it ended, so the
person knows the photo is the one place left to read the missing lines from.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LineReread, Purchase
from app.models.purchases import REREAD_OPEN


async def last_transcribe(db: AsyncSession, purchase_id: uuid.UUID) -> dict[str, Any] | None:
    found = (
        await db.execute(
            select(LineReread)
            .where(
                LineReread.purchase_id == purchase_id,
                LineReread.mode == "transcribe",
                LineReread.status.not_in(REREAD_OPEN),
            )
            .order_by(LineReread.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return None if found is None else {"status": found.status, "at": found.created_at}


def header_fill(purchase: Purchase, header: dict[str, Any]) -> dict[str, Any]:
    """What a new header reading gives that the purchase is missing (#491).

    A value someone set, or the first reading found, is never replaced: only a
    location not chosen, a date or total the reader could not find, and a tax
    left blank.
    """
    fill: dict[str, Any] = {}
    location = header.get("location") or {}
    if purchase.vendor_location_id is None and location.get("vendor_location_id"):
        fill["vendor_location_id"] = location["vendor_location_id"]
        for candidate in location.get("candidates") or []:
            if candidate.get("vendor_location_id") == location["vendor_location_id"]:
                vendor, branch = candidate.get("vendor_name"), candidate.get("location_name")
                # A branch named as its vendor is named once.
                named = vendor if branch in (None, vendor) else f"{vendor}, {branch}"
                fill["location_name"] = named
    if "purchased_at_missing" in purchase.flags and header.get("purchased_at"):
        fill["purchased_at"] = header["purchased_at"]
    if "total_missing" in purchase.flags and header.get("total") is not None:
        fill["total"] = header["total"]
    if purchase.tax is None and header.get("tax") is not None:
        fill["tax"] = header["tax"]
    return fill
