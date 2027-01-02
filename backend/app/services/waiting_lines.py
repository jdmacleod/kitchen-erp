"""Queued lines resolved by what was learned after they were committed: a product's code
(2G with 2M), or their own exact wording (2D, #589)."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.ingest.lines import LEFT_WAITING, ZERO_ROW_FLAGS
from app.models import (
    AppUser,
    ProductIdentifier,
    Purchase,
    PurchaseLine,
    ReceiptAlias,
)
from app.models.geo import VendorLocation
from app.services.purchases import get_purchase
from app.services.resolution import code_rung, commit_purchase, take_alias


async def match_waiting(
    db: AsyncSession,
    user: AppUser,
    product_id: uuid.UUID,
    held: list[dict[str, Any]] | None = None,
    *,
    skip: Collection[uuid.UUID] = (),
) -> int:
    """Run the code rung again over queued lines that print one of the product's codes.

    A product often gains its barcode after the receipts that bought it were read:
    a clipped page, an edit, a remembered code. Lines already in the to-identify
    queue are not read again on their own, so this gives them the identifier rung
    a new receipt gets, and prices the ones it resolves. Aliases, similar names
    and the model are left to the queue, so saving a product never waits on them.
    A weighed code whose line reads differently is left waiting with the match as
    a suggestion, and listed in ``held``. Lines in ``skip`` are left alone: a person
    just said they aren't this product. Returns how many resolved.
    """
    codes = (
        await db.execute(
            select(ProductIdentifier.scheme, ProductIdentifier.value).where(
                ProductIdentifier.product_id == product_id
            )
        )
    ).all()
    # A barcode may be printed without its leading zeros; the ladder reads it exactly.
    cores = {value.lstrip("0") if scheme == "gtin" else value for scheme, value in codes}
    cores = {c for c in cores if len(c) >= 3}
    if not cores:
        return 0
    rows = (
        await db.execute(
            select(PurchaseLine.id, PurchaseLine.purchase_id)
            .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
            .where(
                Purchase.status == "committed",
                PurchaseLine.line_kind == "item",
                PurchaseLine.resolution == "unmatched",
                PurchaseLine.removed_at.is_(None),
                PurchaseLine.id.not_in(skip),
                or_(
                    *(PurchaseLine.raw_text.contains(c, autoescape=True) for c in cores),
                    *(PurchaseLine.printed_text.contains(c, autoescape=True) for c in cores),
                ),
            )
        )
    ).all()
    waiting: dict[uuid.UUID, set[uuid.UUID]] = {}
    for line_id, purchase_id in rows:
        waiting.setdefault(purchase_id, set()).add(line_id)
    resolved = 0
    for purchase_id, line_ids in waiting.items():
        purchase = await get_purchase(db, purchase_id, lock=True)
        changed = False
        vendor_id = purchase.vendor_location.vendor_id if purchase.vendor_location else None
        for line in purchase.lines:
            if line.id in line_ids and line.resolution == "unmatched":
                # Only the code rung: a line that merely contains the digits must
                # not wait on aliases or the model while a person saves a product.
                record: dict[str, Any] = {"rung": None}
                await code_rung(db, line, vendor_id, record)
                if record["rung"] == "identifier":
                    changed = True
                    resolved += 1
                elif "held" in record:
                    offered = record["held"]
                    rest = [
                        x for x in line.suggestions if x.get("product_id") != offered["product_id"]
                    ]
                    line.suggestions = [offered, *rest]
                    if held is not None:
                        held.append(
                            {"purchase_id": purchase_id, "line_id": line.id, "text": line.raw_text}
                        )
        await db.commit()
        if changed:
            await commit_purchase(db, user, purchase_id)
    return resolved


def _settled() -> ColumnElement[bool]:
    """A confirmed alias whose wording no purchase still in review has a person's answer
    for. An answer writes the alias at once but can change until the commit, and by then
    a waiting line it had resolved would keep the first one."""
    line, purchase, location = aliased(PurchaseLine), aliased(Purchase), aliased(VendorLocation)
    in_review = (
        select(line.id)
        .join(purchase, purchase.id == line.purchase_id)
        .join(location, location.id == purchase.vendor_location_id)
        .where(
            purchase.status.in_(("draft", "reviewed")),
            location.vendor_id == ReceiptAlias.vendor_id,
            line.raw_text_norm == ReceiptAlias.raw_text_norm,
            line.resolved_by.is_not(None),
            line.removed_at.is_(None),
        )
        .correlate(ReceiptAlias)
    )
    return and_(ReceiptAlias.confirmed_count >= 1, ~in_review.exists())


async def match_wording(
    db: AsyncSession, user: AppUser | None = None, *, committed: Purchase | None = None
) -> int:
    """Resolve queued lines whose exact wording a person has confirmed at their vendor.

    A line is read against the learned wording once, when its receipt is. One read
    before the wording was learned, or before a normalizer migration gave both the same
    key, would otherwise wait for a person to give the same answer again. Each gets the
    rungs a new receipt gets, code first, and its price is dated by its purchase and
    entered by ``user``, or by whoever entered the purchase when nobody is there.

    ``committed`` looks only at the wording of that purchase's lines, for the moment it
    is committed. Similar wording never resolves a line. Returns how many resolved.
    """
    query = (
        select(PurchaseLine.id, PurchaseLine.purchase_id, ReceiptAlias.id)
        .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
        .join(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .join(
            ReceiptAlias,
            (ReceiptAlias.vendor_id == VendorLocation.vendor_id)
            & (ReceiptAlias.raw_text_norm == PurchaseLine.raw_text_norm),
        )
        .where(
            Purchase.status == "committed",
            PurchaseLine.line_kind == "item",
            PurchaseLine.resolution == "unmatched",
            PurchaseLine.removed_at.is_(None),
            ~PurchaseLine.flags.overlap([*ZERO_ROW_FLAGS, LEFT_WAITING]),
            _settled(),
        )
        .order_by(Purchase.purchased_at, PurchaseLine.purchase_id)
    )
    if committed is not None:
        if committed.vendor_location is None:
            return 0
        norms = {ln.raw_text_norm for ln in committed.lines if ln.raw_text_norm}
        query = query.where(
            ReceiptAlias.vendor_id == committed.vendor_location.vendor_id,
            ReceiptAlias.raw_text_norm.in_(norms),
        )
    waiting: dict[uuid.UUID, dict[uuid.UUID, uuid.UUID]] = {}
    for line_id, purchase_id, alias_id in (await db.execute(query)).all():
        waiting.setdefault(purchase_id, {})[line_id] = alias_id
    resolved = 0
    for purchase_id, aliases in waiting.items():
        resolved += await _match_purchase(db, user, purchase_id, aliases)
    return resolved


async def _match_purchase(
    db: AsyncSession,
    user: AppUser | None,
    purchase_id: uuid.UUID,
    aliases: dict[uuid.UUID, uuid.UUID],
) -> int:
    """One purchase's lines, by line id, under its lock and in one transaction: a line
    answered or left waiting, a purchase reopened, or wording answered in a review since
    they were listed is left as it is."""
    purchase = await get_purchase(db, purchase_id, lock=True)
    resolved = 0
    if purchase.status == "committed" and purchase.vendor_location is not None:
        for line in purchase.lines:
            alias_id = aliases.get(line.id)
            if alias_id is None or line.resolution != "unmatched" or LEFT_WAITING in line.flags:
                continue
            record: dict[str, Any] = {"rung": None}
            await code_rung(db, line, purchase.vendor_location.vendor_id, record)
            if record["rung"] is None:
                alias = await db.scalar(
                    select(ReceiptAlias)
                    .where(ReceiptAlias.id == alias_id, _settled())
                    .execution_options(populate_existing=True)
                )
                if alias is None or alias.raw_text_norm != line.raw_text_norm:
                    continue
                await take_alias(db, line, alias, record)
            resolved += record["rung"] is not None
    if not resolved:
        await db.commit()  # nothing to write: only the lock to let go
        return 0
    by = user or await db.get(AppUser, purchase.entered_by)
    assert by is not None  # the foreign key  # noqa: S101
    await commit_purchase(db, by, purchase_id)
    return resolved


async def match_all_waiting(db: AsyncSession, user: AppUser) -> tuple[int, int]:
    """``match_wording`` over every waiting line, then ``match_waiting`` for every product
    with a code: a catch-up for what was learned before lines matched on their own.
    Returns (lines resolved, products checked)."""
    products = (await db.execute(select(ProductIdentifier.product_id).distinct())).scalars().all()
    resolved = await match_wording(db, user)
    for product_id in products:
        resolved += await match_waiting(db, user, product_id)
    return resolved, len(products)
