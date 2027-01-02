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

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.ingest.lines import LEFT_WAITING
from app.models import AppUser, Product, ProductProposal, Purchase, PurchaseLine, ReceiptAlias
from app.models.geo import Vendor, VendorLocation
from app.services import best_by, line_words, pricebook, proposals
from app.services.purchases import get_purchase, live_observations


async def _standing(db: AsyncSession, product_id: uuid.UUID | str | None) -> Product | None:
    """The product, or the one it was merged into: its lines and wording went there."""
    product = await db.get(Product, uuid.UUID(str(product_id))) if product_id else None
    seen = set()
    while product is not None and product.merged_into is not None and product.id not in seen:
        seen.add(product.id)
        product = await db.get(Product, product.merged_into)
    return product


async def _had_it_before(db: AsyncSession, result: dict[str, Any], product: Product) -> bool:
    before = await _standing(db, (result.get("wording_before") or {}).get("product_id"))
    return before is not None and before.id == product.id


async def _wording(
    db: AsyncSession, proposal: ProductProposal, *, lock: bool = False
) -> ReceiptAlias | None:
    stmt = select(ReceiptAlias).where(
        ReceiptAlias.vendor_id == proposal.for_vendor_id,
        ReceiptAlias.raw_text_norm == proposal.for_raw_text_norm,
    )
    return await db.scalar(stmt.with_for_update() if lock else stmt)


async def _still_taught(db: AsyncSession, proposal: ProductProposal, product: Product) -> bool:
    """Whether the next receipt with the wording would still be matched because of the
    clip, which outlasts the lines: a person may have removed them all."""
    result = proposal.result or {}
    if not result.get("identified_lines") or result.get("match_undone"):
        return False
    alias = await _wording(db, proposal)
    taught = alias is not None and alias.product_id == product.id
    return taught and not await _had_it_before(db, result, product)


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
    if not await _had_it_before(db, result, product):
        # Lines that were this product already are not the clip's: the wording may have
        # meant it once, then something else.
        older = [uuid.UUID(i) for i in result.get("older_line_ids") or []]
        made.append(
            and_(
                PurchaseLine.id.not_in(older),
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
            # Most clips matched no lines; they are never loaded.
            ProductProposal.result["identified_lines"].as_integer() > 0,
            ProductProposal.result["match_undone"].as_string().is_(None),
        )
        .order_by(ProductProposal.decided_at.desc())
    )
    out = []
    for proposal, vendor_name in rows.all():
        product = await _standing(db, proposal.product_id)
        lines = await _matched(db, proposal, product) if product else []
        if lines or (product and await _still_taught(db, proposal, product)):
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
    alias = await _wording(db, proposal, lock=True)
    if alias is None or alias.product_id != product.id:
        return alias is not None
    earlier = await _standing(db, before["product_id"]) if before else None
    if before is None or (before["product_id"] and earlier is None):
        await db.delete(alias)
        return False
    alias.disposition = before["disposition"]
    alias.product_id = earlier.id if earlier else None
    alias.supply_category = before["supply_category"]
    alias.confirmed_count = before["confirmed_count"]
    return True


async def _forget_words(
    db: AsyncSession, proposal: ProductProposal, product: Product, wanted: set[uuid.UUID]
) -> None:
    """Count the printed words the clip taught once less for each line that taught them,
    removed ones included. What was taught is recorded, since the name may have changed."""
    result = proposal.result or {}
    vendor_id, norm = proposal.for_vendor_id, proposal.for_raw_text_norm
    if vendor_id is None or not norm:
        return
    taught = result.get("taught_words")
    pairs = line_words.align(norm, product.name) if taught is None else taught
    ids = result.get("identified_line_ids")
    times = await db.scalar(
        select(func.count(PurchaseLine.id)).where(
            PurchaseLine.id.in_(wanted if ids is None else [uuid.UUID(i) for i in ids]),
            PurchaseLine.product_id == product.id,
            PurchaseLine.resolution == "manual",
        )
    )
    for word, expansion in sorted((w, e) for w, e in pairs):
        for _ in range(times or 0):
            await line_words.forget(db, vendor_id, word, expansion)


async def undo(db: AsyncSession, user: AppUser, proposal_id: uuid.UUID) -> int:
    """Undo the match, all of it or none. Returns how many lines went back."""
    proposal = await proposals.get_proposal(db, proposal_id, lock=True)
    if (proposal.result or {}).get("match_undone"):
        raise ApiError(409, "already_undone", "That match was already undone.")
    product = await _standing(db, proposal.product_id)
    matched = await _matched(db, proposal, product) if product else []
    if product is None or not (matched or await _still_taught(db, proposal, product)):
        raise ApiError(409, "nothing_to_undo", "No receipt line still has that match.")
    wanted = {line_id for line_id, _ in matched}
    # The purchases first, in one order, then the wording: as deciding a line locks them.
    purchase_ids = sorted({pid for _, pid in matched})
    purchases = [await get_purchase(db, pid, lock=True) for pid in purchase_ids]
    means_something = await _forget_wording(db, proposal, product)
    await _forget_words(db, proposal, product, wanted)
    undone = 0
    for purchase in purchases:
        live = await live_observations(db, purchase)
        for line in purchase.lines:
            # Read again under the lock: a person may have answered it meanwhile.
            if line.id not in wanted or line.product_id != product.id:
                continue
            if line.id in live:
                await pricebook.void(db, live[line.id], "clip match undone", user)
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
