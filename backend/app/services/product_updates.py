"""Which lookup answers are worth a person's time as a Product update (04, 2N; #588).

The rule itself is pure and lives in ``app.catalog.product_changes``; this module loads
what it compares: the product, its stores' names, and the updates already put to a person.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import product_changes
from app.catalog import proposals as merging
from app.catalog.brand_names import name_key
from app.models import Product, ProductImage, ProductProposal, VendorListing
from app.models.geo import Vendor
from app.services import brands

# Set in an update's ``match`` when a person asked for the lookup: what they decided
# before may come back, so tidying up leaves it alone too.
ASKED_FOR = "asked_for"


async def held(db: AsyncSession, product: Product) -> product_changes.Held:
    stores = await db.execute(
        select(Vendor.name, Vendor.brand)
        .join(VendorListing, VendorListing.vendor_id == Vendor.id)
        .where(VendorListing.product_id == product.id)
        .distinct()
    )
    return product_changes.Held(
        kind=product.kind,
        brand=product.brand,
        brand_id=product.brand_id,
        pack=(
            {"qty": format(product.pack_qty, "f"), "unit": product.pack_unit}
            if product.pack_qty is not None
            else None
        ),
        pack_count=product.pack_count,
        gtins=frozenset(i.value for i in product.identifiers if i.scheme == "gtin"),
        store_keys=frozenset(name_key(n) for row in stores for n in row if n),
    )


async def _brand_ids(
    db: AsyncSession, all_fields: Iterable[product_changes.Fields]
) -> dict[str, uuid.UUID | None]:
    texts = {
        str(c.value)
        for fields in all_fields
        for c in merging.candidates_of(fields)
        if c.field == "brand" and c.value
    }
    found = {text: await brands.find_brand(db, text) for text in texts}
    return {text: brand.id if brand else None for text, brand in found.items()}


async def _updates(db: AsyncSession, product_id: uuid.UUID) -> list[ProductProposal]:
    """The product's updates a person was asked about, or still is. A superseded one
    was replaced before anyone answered it."""
    return list(
        (
            await db.execute(
                select(ProductProposal).where(
                    ProductProposal.product_id == product_id,
                    ProductProposal.kind == "product_update",
                    ProductProposal.status != "superseded",
                )
            )
        ).scalars()
    )


async def whats_new(db: AsyncSession, proposal: ProductProposal) -> list[str] | None:
    """The fields review lists under "What's new", for a pending update; else None."""
    if proposal.kind != "product_update" or proposal.status != "pending":
        return None
    product = await db.get(Product, proposal.product_id) if proposal.product_id else None
    if product is None:
        return None
    ids = await _brand_ids(db, [proposal.fields])
    return list(product_changes.whats_new(await held(db, product), proposal.fields, ids))


@dataclass(frozen=True)
class Worth:
    """What an answer brings that a person hasn't been asked about. ``kept`` is the
    merged fields an update may carry: Accept writes what an update holds, so one that
    was ruled out is left off it (``lookup_answer`` still has the whole answer)."""

    fields: dict[str, Any]
    photos: frozenset[str]
    kept: dict[str, Any]

    def __bool__(self) -> bool:
        return bool(self.fields or self.photos)


async def worth_asking(
    db: AsyncSession,
    product: Product,
    fields: product_changes.Fields,
    photos: Collection[str] = (),
    *,
    again: bool = False,
    among: list[ProductProposal] | None = None,
) -> Worth:
    """What an answer says that the product lacks and no update already asked.

    `photos` are upload digests. `again` is for a lookup a person asked for: what they
    decided before may come back, but a question still waiting is not asked twice.
    `among` is the updates to compare with, every one of the product's by default.
    """
    earlier = await _updates(db, product.id) if among is None else among
    if again:
        earlier = [p for p in earlier if p.status == "pending"]
    ids = await _brand_ids(db, [fields, *(p.fields for p in earlier)])
    has = await held(db, product)
    news = product_changes.whats_new(has, fields, ids)
    news = product_changes.not_yet_asked(news, (p.fields for p in earlier), ids)
    kept = {k: v for k, v in fields.items() if k not in product_changes.FIELDS or k in news}
    # Again on what is left: pieces say nothing without the size they came with.
    news = product_changes.whats_new(has, kept, ids)
    kept = {k: v for k, v in kept.items() if k not in product_changes.FIELDS or k in news}
    seen: set[str] = set()
    if photos:
        rows = await db.scalars(
            select(ProductImage.upload_sha256).where(
                ProductImage.upload_sha256.in_(photos),
                or_(
                    ProductImage.product_id == product.id,
                    ProductImage.proposal_id.in_([p.id for p in earlier]),
                ),
            )
        )
        seen = set(rows)
    return Worth(news, frozenset(photos) - seen, kept)


async def _new_listing(db: AsyncSession, proposal: ProductProposal) -> bool:
    if not proposal.listing:
        return False
    known = await db.scalar(
        select(VendorListing.id).where(
            VendorListing.product_id == proposal.product_id,
            VendorListing.vendor_id == uuid.UUID(proposal.listing["vendor_id"]),
            VendorListing.canonical_url == proposal.listing["canonical_url"],
        )
    )
    return known is None


@dataclass
class Tidied:
    waiting: int = 0
    closed: int = 0


async def close_repeats(db: AsyncSession, *, dry_run: bool) -> Tidied:
    """Close waiting updates today's rule would not have opened. The oldest of several
    that ask the same is kept. They are superseded, not rejected: nobody decided them."""
    pending = list(
        (
            await db.execute(
                select(ProductProposal)
                .where(
                    ProductProposal.kind == "product_update", ProductProposal.status == "pending"
                )
                .order_by(ProductProposal.created_at, ProductProposal.id)
                .with_for_update(skip_locked=True)
            )
        ).scalars()
    )
    out = Tidied(waiting=len(pending))
    closed: set[uuid.UUID] = set()
    later = {p.id for p in pending}
    for proposal in pending:
        later.discard(proposal.id)
        product = await db.get(Product, proposal.product_id) if proposal.product_id else None
        if product is None or await _new_listing(db, proposal):
            continue
        if any(c.source == "person" for c in merging.candidates_of(proposal.fields)):
            continue  # someone is working on it
        earlier = [
            p
            for p in await _updates(db, product.id)
            if p.id != proposal.id and p.id not in closed and p.id not in later
        ]
        photos = set(
            await db.scalars(
                select(ProductImage.upload_sha256).where(ProductImage.proposal_id == proposal.id)
            )
        )
        asked_for = bool((proposal.match or {}).get(ASKED_FOR))
        if await worth_asking(db, product, proposal.fields, photos, again=asked_for, among=earlier):
            continue
        closed.add(proposal.id)
        if not dry_run:
            proposal.status, proposal.decided_at = "superseded", datetime.now(UTC)
            proposal.result = {"closed": "nothing_new"}
    out.closed = len(closed)
    if dry_run:
        await db.rollback()
    else:
        await db.commit()
    return out
