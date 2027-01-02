"""A product's page on its maker's own site (04, 2M; #683).

Some stores don't list what they sell, so a person clips the maker's page instead. Its
word on the brand, barcode, size and ingredients counts as the manufacturer's. Its price
is the maker's, not a store's: it is kept beside the page for reference and is never a
price observation.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import proposals as merging
from app.models import MakerPage, MakerSite, Product, ProductCapture, ProductProposal
from app.models.base import new_id
from app.services.vendor_pages import page_host

# What a maker knows best. Its title keeps its rank: a page's title is a page's title.
_MAKER_FIELDS = frozenset({"brand", "gtin", "pack", "pieces", "ingredients_text"})
_PAGE_SOURCES = frozenset({"page_data", "page_meta"})


async def site_name(db: AsyncSession, page_url: str) -> str | None:
    """The maker a person said this page's site belongs to."""
    host = page_host(page_url)
    return await db.scalar(select(MakerSite.name).where(MakerSite.host == host)) if host else None


async def settle_site(
    db: AsyncSession, page_url: str, *, maker: str | None, not_maker: bool
) -> str | None:
    """The page's maker, remembering the person's answer for the site: a maker named now,
    or that it isn't one after all. With neither, what was answered before. No commit."""
    host = page_host(page_url)
    if not host:
        return None
    if not_maker:
        await db.execute(delete(MakerSite).where(MakerSite.host == host))
        return None
    if maker is None:
        return await site_name(db, page_url)
    # Two first pages of one site may arrive at once: the later answer wins.
    await db.execute(
        insert(MakerSite)
        .values(id=new_id(), host=host, name=maker)
        .on_conflict_do_update(
            constraint="uq_maker_site_host", set_={"name": maker, "updated_at": func.now()}
        )
    )
    return maker


def as_maker(
    candidates: list[merging.Candidate], maker: str, canonical: str
) -> list[merging.Candidate]:
    """The page's evidence, on the maker's word, with its address so that the page is
    known again. The maker is the brand when the page names none."""
    out = [
        replace(c, source="manufacturer")
        if c.field in _MAKER_FIELDS and c.source in _PAGE_SOURCES
        else c
        for c in candidates
    ]
    if not any(c.field == "brand" for c in out):
        out.append(merging.Candidate("brand", maker, "manufacturer"))
    out.append(merging.Candidate("url", canonical, "page_data"))
    return out


async def product_at(db: AsyncSession, canonical: str) -> uuid.UUID | None:
    return await db.scalar(select(MakerPage.product_id).where(MakerPage.canonical_url == canonical))


async def of_proposal(db: AsyncSession, proposal: ProductProposal) -> dict[str, Any] | None:
    """The maker, address and price of a proposal clipped from a maker's page."""
    capture = await db.get(ProductCapture, proposal.capture_id) if proposal.capture_id else None
    name = capture.payload.get("maker") if capture else None
    url = merging.value(proposal.fields, "url")
    if not name or not url:
        return None
    price = merging.price_basis(merging.value(proposal.fields, "price"))
    return {"name": name, "url": url, "price": price}


async def one_at_a_time(db: AsyncSession, canonical: str) -> None:
    """Holds the page until the transaction ends. Unlike a store's page or a barcode it
    has no unique key, so of two clips at once, the second waits and replaces the first."""
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:page, 0))"),
        {"page": f"maker-page {canonical}"},
    )


async def supersede_older(db: AsyncSession, proposal: ProductProposal) -> None:
    """One waiting proposal for a maker's page, as for a store's (PR5). No commit."""
    url = merging.value(proposal.fields, "url")
    others = await db.scalars(
        select(ProductProposal)
        .where(
            ProductProposal.status == "pending",
            ProductProposal.id != proposal.id,
            ProductProposal.listing.is_(None),
            ProductProposal.kind == "new_product",  # an update is a lookup's question
            ProductProposal.fields["url"]["value"].astext == url,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    for other in others.all():
        if other.status == "pending":
            other.status = "superseded"
            other.decided_at = datetime.now(UTC)
            other.result = {"superseded_by": str(proposal.id)}


async def save(
    db: AsyncSession, proposal: ProductProposal, product: Product, now: datetime
) -> None:
    """Keep the maker's page on the product it was accepted as. No commit."""
    found = await of_proposal(db, proposal)
    if found is None:
        return
    page = await db.scalar(
        select(MakerPage).where(MakerPage.canonical_url == found["url"]).with_for_update()
    )
    if page is None:
        page = MakerPage(id=new_id(), canonical_url=found["url"])
        db.add(page)
    price = found["price"]
    page.maker_name = found["name"]
    page.product_id = product.id
    page.price_amount = Decimal(price["amount"]) if price else None
    page.price_qty = Decimal(price["qty"]) if price else None
    page.price_unit = price["unit"] if price else None
    page.last_captured_at = now
    await db.flush()


async def pages_of(db: AsyncSession, product_id: uuid.UUID) -> list[MakerPage]:
    rows = await db.scalars(
        select(MakerPage)
        .where(MakerPage.product_id == product_id)
        .order_by(MakerPage.last_captured_at.desc())
    )
    return list(rows)
