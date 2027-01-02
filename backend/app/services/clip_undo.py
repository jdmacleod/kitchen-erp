"""Taking back the match a clipped page made with waiting receipt lines (04, 2D; #684).

Accepting a page clipped for a group identifies its lines and teaches the store's
wording. When the page was about something else, one Undo returns those lines to To
identify, voids their prices and forgets the wording. The product stays, and so does
any line a person has since pointed elsewhere.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.ingest.lines import LEFT_WAITING
from app.models import AppUser, Product, ProductProposal, Purchase, PurchaseLine, ReceiptAlias
from app.models.geo import Vendor, VendorLocation
from app.services import best_by, line_words, pricebook, proposals
from app.services.purchases import get_purchase, live_observations


async def _product(db: AsyncSession, proposal: ProductProposal) -> Product | None:
    """The proposal's product, or the one it was merged into: its lines went there."""
    product = await db.get(Product, proposal.product_id) if proposal.product_id else None
    if product is not None and product.merged_into is not None:
        return await db.get(Product, product.merged_into)
    return product


def _had_it_before(result: dict[str, Any], product_id: uuid.UUID) -> bool:
    before = result.get("wording_before") or {}
    return before.get("product_id") == str(product_id)


async def _matched(
    db: AsyncSession, proposal: ProductProposal, product: Product
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(line, purchase) for each line that is this product because of the clip: those
    accepting it identified, and those read since by the wording it taught."""
    result = proposal.result or {}
    if not result.get("identified_lines") or result.get("match_undone"):
        return []
    by_wording = ["alias"]
    made = []
    if (ids := result.get("identified_line_ids")) is not None:
        made.append(PurchaseLine.id.in_([uuid.UUID(i) for i in ids]))
    else:  # accepted before the lines were recorded
        by_wording.append("manual")
    if not _had_it_before(result, product.id):
        made.append(
            and_(
                VendorLocation.vendor_id == proposal.for_vendor_id,
                PurchaseLine.raw_text_norm == proposal.for_raw_text_norm,
                PurchaseLine.resolution.in_(by_wording),
            )
        )
    rows = await db.execute(
        select(PurchaseLine.id, PurchaseLine.purchase_id)
        .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
        .join(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(
            PurchaseLine.product_id == product.id,
            PurchaseLine.removed_at.is_(None),
            Purchase.status != "voided",
            or_(*made),
        )
        .order_by(PurchaseLine.purchase_id, PurchaseLine.seq)
    )
    return [(line_id, purchase_id) for line_id, purchase_id in rows]


async def matches_of(db: AsyncSession, product_id: uuid.UUID) -> list[dict[str, Any]]:
    """The product's clip matches that can still be undone, newest first."""
    rows = await db.execute(
        select(ProductProposal, Vendor.name)
        .join(Product, Product.id == ProductProposal.product_id)
        .join(Vendor, Vendor.id == ProductProposal.for_vendor_id)
        .where(
            or_(Product.id == product_id, Product.merged_into == product_id),
            ProductProposal.status == "accepted",
        )
        .order_by(ProductProposal.decided_at.desc())
    )
    out = []
    for proposal, vendor_name in rows.all():
        product = await _product(db, proposal)
        lines = await _matched(db, proposal, product) if product else []
        if lines:
            out.append(
                {
                    "proposal_id": proposal.id,
                    "vendor_name": vendor_name,
                    "raw_text_norm": proposal.for_raw_text_norm,
                    "lines": len(lines),
                }
            )
    return out


async def _forget_wording(db: AsyncSession, proposal: ProductProposal, product: Product) -> bool:
    """Put the store's wording back as it was before the clip, unless a person has since
    given it another meaning. True when it meant something before."""
    before = (proposal.result or {}).get("wording_before")
    alias = await db.scalar(
        select(ReceiptAlias)
        .where(
            ReceiptAlias.vendor_id == proposal.for_vendor_id,
            ReceiptAlias.raw_text_norm == proposal.for_raw_text_norm,
        )
        .with_for_update()
    )
    if alias is None or alias.product_id != product.id:
        return alias is not None
    earlier = before and before["product_id"]
    if before is None or (earlier and await db.get(Product, uuid.UUID(earlier)) is None):
        await db.delete(alias)
        return False
    alias.disposition = before["disposition"]
    alias.product_id = uuid.UUID(earlier) if earlier else None
    alias.supply_category = before["supply_category"]
    alias.confirmed_count = before["confirmed_count"]
    return True


async def undo(db: AsyncSession, user: AppUser, proposal_id: uuid.UUID) -> int:
    """Undo the match, all of it or none. Returns how many lines went back."""
    proposal = await proposals.get_proposal(db, proposal_id, lock=True)
    if (proposal.result or {}).get("match_undone"):
        raise ApiError(409, "already_undone", "That match was already undone.")
    product = await _product(db, proposal)
    matched = await _matched(db, proposal, product) if product else []
    if product is None or not matched:
        raise ApiError(409, "nothing_to_undo", "No receipt line still has that match.")
    wanted = {line_id for line_id, _ in matched}
    means_something = await _forget_wording(db, proposal, product)
    undone = 0
    for purchase_id in dict.fromkeys(pid for _, pid in matched):
        purchase = await get_purchase(db, purchase_id, lock=True)
        live = await live_observations(db, purchase)
        for line in purchase.lines:
            # Read again under the lock: a person may have answered it meanwhile.
            if line.id not in wanted or line.product_id != product.id:
                continue
            if line.id in live:
                await pricebook.void(db, live[line.id], "clip match undone", user)
            if line.resolution == "manual" and line.raw_text_norm:
                for word, expansion in line_words.align(line.raw_text_norm, product.name):
                    await line_words.forget(db, proposal.for_vendor_id, word, expansion)
            line.product_id = None
            line.resolution = "unmatched"
            line.resolved_by = None
            line.resolution_confidence = None
            line.flags = [f for f in line.flags if f not in ("price_outlier", LEFT_WAITING)]
            if means_something:
                # The wording's own meaning must not claim the line before a person does.
                line.flags = [*line.flags, LEFT_WAITING]
            await db.flush()
            await best_by.refresh(db, purchase, [line], repointed=[line.id])
            undone += 1
    proposal = await proposals.get_proposal(db, proposal_id)
    proposal.result = {
        **(proposal.result or {}),
        "match_undone": {"at": datetime.now(UTC).isoformat(), "lines": undone},
    }
    await db.commit()
    return undone
