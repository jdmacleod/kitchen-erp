"""The to-identify queue (04, 2D): unmatched item lines on committed purchases.

Grouped by vendor and normalized wording, so one answer applies to every line
that reads alike. Answering goes through ``resolution.decide_line``, as review
does: a product, ignore, or a kitchen supply (2T), each learned as an alias.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import proposals as merging
from app.catalog import receipt_codes
from app.ingest.lines import LEFT_WAITING, ZERO_ROW_FLAGS
from app.models import AppUser, Product, ProductProposal, Purchase, PurchaseLine, ReceiptAlias
from app.models.geo import Vendor, VendorLocation
from app.services import line_words
from app.services.resolution import decide_line


async def to_identify(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await db.execute(
        text(
            """
            SELECT v.id AS vendor_id, v.name AS vendor_name, v.search_url, pl.raw_text_norm,
                   count(*) AS line_count,
                   json_agg(json_build_object(
                       'line_id', pl.id, 'purchase_id', p.id, 'raw_text', pl.raw_text,
                       'purchased_at', p.purchased_at, 'line_total', pl.line_total::text,
                       'qty', pl.qty::text, 'unit', pl.unit
                   ) ORDER BY p.purchased_at DESC) AS lines
            FROM purchase_line pl
            JOIN purchase p ON p.id = pl.purchase_id
            JOIN vendor_location vl ON vl.id = p.vendor_location_id
            JOIN vendor v ON v.id = vl.vendor_id
            WHERE p.status = 'committed' AND pl.line_kind = 'item'
              AND pl.resolution = 'unmatched' AND pl.removed_at IS NULL
              AND NOT pl.flags && CAST(:zero AS varchar[])
            GROUP BY v.id, v.name, v.search_url, pl.raw_text_norm
            ORDER BY max(p.purchased_at) DESC
            """
        ),
        {"zero": list(ZERO_ROW_FLAGS)},
    )
    return [dict(r) for r in rows.mappings()]


def elsewhere(groups: list[dict[str, Any]]) -> dict[tuple[str, str | None], list[dict]]:
    """Per group, the other vendors where the same wording waits, most lines first:
    one answer may serve them all, though each vendor learns its own wording."""
    by_text: dict[str, list[dict[str, Any]]] = {}
    for g in groups:
        if g["raw_text_norm"]:
            by_text.setdefault(g["raw_text_norm"], []).append(g)
    out: dict[tuple[str, str | None], list[dict]] = {}
    for same in by_text.values():
        if len(same) < 2:
            continue
        for g in same:
            out[(str(g["vendor_id"]), g["raw_text_norm"])] = [
                {
                    "vendor_id": o["vendor_id"],
                    "vendor_name": o["vendor_name"],
                    "line_count": o["line_count"],
                }
                for o in sorted(same, key=lambda o: (-o["line_count"], o["vendor_name"]))
                if o is not g
            ]
    return out


def _queued(vendor_id: uuid.UUID, raw_text_norm: str):
    return (
        select(PurchaseLine.id, PurchaseLine.purchase_id)
        .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
        .join(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(
            Purchase.status == "committed",
            PurchaseLine.line_kind == "item",
            PurchaseLine.resolution == "unmatched",
            PurchaseLine.raw_text_norm == raw_text_norm,
            PurchaseLine.removed_at.is_(None),
            ~PurchaseLine.flags.overlap(list(ZERO_ROW_FLAGS)),
            VendorLocation.vendor_id == vendor_id,
        )
    )


async def queue_codes(
    db: AsyncSession, groups: list[dict[str, Any]]
) -> dict[tuple[str, str | None], dict[str, str]]:
    """Per to-identify group, the code its lines carry, read with its vendor's layout."""
    out: dict[tuple[str, str | None], dict[str, str]] = {}
    vendors: dict[str, Vendor | None] = {}
    for group in groups:
        key = str(group["vendor_id"])
        if key not in vendors:
            vendors[key] = await db.get(Vendor, uuid.UUID(key))
        vendor = vendors[key]
        if vendor is None or not group["lines"]:
            continue
        raw = group["lines"][0].get("raw_text") or ""
        offer = receipt_codes.read(raw, vendor.code_position, vendor.rw_layout).offer
        if offer is not None:
            out[(key, group["raw_text_norm"])] = {"scheme": offer[0], "value": offer[1]}
    return out


async def queued_line_ids(
    db: AsyncSession, vendor_id: uuid.UUID, raw_text_norm: str
) -> list[uuid.UUID]:
    """The group's lines still waiting in the to-identify queue."""
    return [lid for lid, _ in (await db.execute(_queued(vendor_id, raw_text_norm))).all()]


async def apply_to_identify(
    db: AsyncSession,
    user: AppUser,
    *,
    vendor_id: uuid.UUID,
    raw_text_norm: str,
    product_id: uuid.UUID | None,
    ignore: bool,
    line_ids: list[uuid.UUID] | None,
    supply_category: str | None = None,
) -> int:
    """Identify one queued line and, unless narrowed, every other queued line with
    the same vendor and normalized text. Each emits an observation dated to its
    purchase; a kitchen supply or an ignored line emits none."""
    rows = (await db.execute(_queued(vendor_id, raw_text_norm))).all()
    targets = [(lid, pid) for lid, pid in rows if line_ids is None or lid in set(line_ids)]
    if left := {lid for lid, _ in rows} - {lid for lid, _ in targets}:
        # "Just this line": the wording is learned, but not for the others here (#589).
        # Their purchases are locked first, as every change to one is, so a match in
        # progress ends before the flag is set and a later one sees it.
        held = {pid for lid, pid in rows if lid in left}
        await db.execute(
            select(Purchase.id).where(Purchase.id.in_(held)).order_by(Purchase.id).with_for_update()
        )
        await db.execute(
            update(PurchaseLine)
            .where(
                PurchaseLine.id.in_(left),
                PurchaseLine.resolution == "unmatched",
                ~PurchaseLine.flags.overlap([LEFT_WAITING]),
            )
            .values(flags=func.array_append(PurchaseLine.flags, LEFT_WAITING))
            .execution_options(synchronize_session=False)
        )
    for line_id, purchase_id in targets:
        await decide_line(
            db,
            user,
            purchase_id,
            line_id,
            product_id=product_id,
            ignore=ignore,
            supply_category=supply_category,
        )
    return len(targets)


# --- clips for waiting lines (04, 2D) ------------------------------------------------


# The fields of a page that say what it is about, for comparing with a line's words (#684).
PAGE_WORDS = ("title", "brand", "category")


async def waiting_proposals(db: AsyncSession) -> dict[tuple[str, str], dict[str, Any]]:
    """Per group, the newest pending proposal clipped for its lines, by its title."""
    rows = await db.scalars(
        select(ProductProposal)
        .where(
            ProductProposal.status == "pending",
            ProductProposal.for_vendor_id.is_not(None),
        )
        .order_by(ProductProposal.created_at)
    )
    return {
        (str(p.for_vendor_id), p.for_raw_text_norm or ""): {
            "id": p.id,
            "title": merging.value(p.fields, "title"),
        }
        for p in rows
    }


async def lines_for(db: AsyncSession, proposal: ProductProposal) -> dict[str, Any] | None:
    """The group a proposal was clipped for, with how many of its lines still wait."""
    if proposal.for_vendor_id is None or not proposal.for_raw_text_norm:
        return None
    vendor = await db.get(Vendor, proposal.for_vendor_id)
    if vendor is None:
        return None
    waiting = await queued_line_ids(db, vendor.id, proposal.for_raw_text_norm)
    texts = [merging.value(proposal.fields, name) for name in PAGE_WORDS]
    if strong := (proposal.match or {}).get("strong"):
        # The product the page already is may be named as the receipt names it.
        product = await db.get(Product, uuid.UUID(str(strong["product_id"])))
        texts.append(product.name if product else None)
    return {
        "vendor_id": vendor.id,
        "vendor_name": vendor.name,
        "raw_text_norm": proposal.for_raw_text_norm,
        "waiting": len(waiting),
        "shares_word": await line_words.page_shares_a_word(
            db, vendor.id, proposal.for_raw_text_norm, texts
        ),
    }


async def lines_of(db: AsyncSession, proposal: ProductProposal) -> list[uuid.UUID]:
    """The lines a proposal was clipped for that still wait."""
    if proposal.for_vendor_id is None or not proposal.for_raw_text_norm:
        return []
    return await queued_line_ids(db, proposal.for_vendor_id, proposal.for_raw_text_norm)


async def identify_for_proposal(db: AsyncSession, user: AppUser, proposal: ProductProposal) -> int:
    """Once a clipped proposal is accepted, identify the lines it was clipped for as its
    product, and record how many in its result. Lines answered meanwhile are left be."""
    if proposal.product_id is None or proposal.for_vendor_id is None:
        return 0
    if not proposal.for_raw_text_norm:
        return 0
    # What Undo needs (``clip_undo``): the lines, those the wording had already
    # matched, and what it meant before.
    lines = await queued_line_ids(db, proposal.for_vendor_id, proposal.for_raw_text_norm)
    alias = await db.scalar(
        select(ReceiptAlias).where(
            ReceiptAlias.vendor_id == proposal.for_vendor_id,
            ReceiptAlias.raw_text_norm == proposal.for_raw_text_norm,
        )
    )
    before = alias and {
        "disposition": alias.disposition,
        "product_id": str(alias.product_id) if alias.product_id else None,
        "supply_category": alias.supply_category,
        "confirmed_count": alias.confirmed_count,
    }
    older = await db.scalars(
        select(PurchaseLine.id)
        .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
        .join(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(
            VendorLocation.vendor_id == proposal.for_vendor_id,
            PurchaseLine.raw_text_norm == proposal.for_raw_text_norm,
            PurchaseLine.product_id.is_not(None),
        )
    )
    older_ids = [str(i) for i in older]
    product = await db.get(Product, proposal.product_id)
    taught = line_words.align(proposal.for_raw_text_norm, product.name) if product else []
    # Saved with the first line's match, since each line commits by itself: if a later one
    # fails, those already matched can still be undone.
    if lines:
        proposal.result = {
            **(proposal.result or {}),
            "identified_lines": len(lines),
            "identified_line_ids": [str(i) for i in lines],
            "older_line_ids": older_ids,
            "wording_before": before,
            "taught_words": [list(pair) for pair in taught],
        }
    applied = await apply_to_identify(
        db,
        user,
        vendor_id=proposal.for_vendor_id,
        raw_text_norm=proposal.for_raw_text_norm,
        product_id=proposal.product_id,
        ignore=False,
        line_ids=lines,
    )
    proposal.result = {**(proposal.result or {}), "identified_lines": applied}
    await db.commit()
    return applied
