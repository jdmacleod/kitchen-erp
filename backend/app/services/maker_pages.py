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
from typing import Any, Literal

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import extract as ladder
from app.catalog import proposals as merging
from app.catalog import sizes
from app.core.errors import ApiError
from app.models import MakerPage, MakerSite, Product, ProductCapture, ProductProposal
from app.models.base import new_id
from app.models.geo import Vendor
from app.services.vendor_pages import page_host

# What a maker knows best. Its title keeps its rank: a page's title is a page's title.
_MAKER_FIELDS = frozenset({"brand", "gtin", "pack", "pieces", "ingredients_text"})
VIA_MAKER = "maker"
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


def on_makers_word(candidates: list[merging.Candidate]) -> list[merging.Candidate]:
    """What a page says, as the manufacturer's where the maker knows best."""
    return [
        c
        if c.source not in _PAGE_SOURCES
        else replace(c, source="manufacturer")
        if c.field in _MAKER_FIELDS
        else replace(c, via=VIA_MAKER)  # so that review doesn't call it a store's page
        for c in candidates
    ]


def as_maker(
    candidates: list[merging.Candidate], maker: str, canonical: str, listed: list[sizes.Size]
) -> list[merging.Candidate]:
    """The page's evidence, on the maker's word, with its address so that the page is
    known again. The maker is the brand when the page names none. Of several sizes, only
    the one that is settled counts."""
    out = on_makers_word(sizes.only_of(sizes.settled(listed), None, listed, candidates, canonical))
    if not any(c.field == "brand" for c in out):
        out.append(merging.Candidate("brand", maker, "manufacturer"))
    return out


def sizes_of(capture: ProductCapture | None) -> list[sizes.Size]:
    """The sizes a maker's page lists. A store's page is read as it always was."""
    if capture is None or not capture.payload.get("maker"):
        return []
    page = capture.payload
    return listed_on(
        page["page_url"], page.get("structured_data") or [], page.get("meta") or {}, page["maker"]
    )


def listed_on(
    page_url: str, blocks: list[str], meta: dict[str, str], maker: str
) -> list[sizes.Size]:
    return sizes.read(page_url, blocks, ladder.site_names(page_url, meta, maker))


async def product_of(db: AsyncSession, fields: dict[str, Any]) -> uuid.UUID | None:
    """The product whose maker's page this is; such a page has no listing."""
    if not (url := merging.value(fields, "url")):
        return None
    return await db.scalar(select(MakerPage.product_id).where(MakerPage.canonical_url == str(url)))


async def of_proposal(db: AsyncSession, proposal: ProductProposal) -> dict[str, Any] | None:
    """The maker, address and price of a proposal clipped from a maker's page."""
    capture = await db.get(ProductCapture, proposal.capture_id) if proposal.capture_id else None
    name = capture.payload.get("maker") if capture else None
    url = merging.value(proposal.fields, "url")
    if not name or not url:
        return None
    price = merging.price_basis(merging.value(proposal.fields, "price"))
    known = await db.scalar(
        select(MakerPage.bought_at_vendor_id).where(MakerPage.canonical_url == url)
    )
    vendor_id = proposal.for_vendor_id or known
    store = await db.get(Vendor, vendor_id) if vendor_id else None
    return {"name": name, "url": url, "price": price, "bought_at": _named(store)}


def _named(store: Vendor | None) -> dict[str, Any] | None:
    return {"id": store.id, "name": store.name} if store else None


async def one_at_a_time(db: AsyncSession, canonical: str) -> None:
    """Holds the page until the transaction ends. Unlike a store's page or a barcode it
    has no unique key, so of two clips at once, the second waits and replaces the first."""
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:page, 0))"),
        {"page": f"maker-page {canonical}"},
    )


async def supersede_older(
    db: AsyncSession, proposal: ProductProposal, page: str | None = None
) -> None:
    """One waiting proposal for a maker's page, as for a store's (PR5). Each size has its
    own; ``page`` names the whole page, which one nobody chose a size for is still about.
    No commit."""
    url = merging.value(proposal.fields, "url")
    others = await db.scalars(
        select(ProductProposal)
        .where(
            ProductProposal.status == "pending",
            ProductProposal.id != proposal.id,
            ProductProposal.listing.is_(None),
            ProductProposal.kind == "new_product",  # an update is a lookup's question
            ProductProposal.fields["url"]["value"].astext.in_({url, page or url}),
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
    db: AsyncSession,
    proposal: ProductProposal,
    product: Product,
    now: datetime,
    bought_at: uuid.UUID | Literal["keep"] | None,
) -> None:
    """Keep the maker's page on the product it was accepted as, with the store the person
    buys it at; "keep" leaves the one it has. No commit."""
    found = await of_proposal(db, proposal)
    if found is None:
        return
    capture = await db.get(ProductCapture, proposal.capture_id) if proposal.capture_id else None
    if proposal.chosen_size is None and sizes.asks(sizes_of(capture)):
        raise ApiError(409, "size_not_chosen", "Say which size you buy first.")
    if isinstance(bought_at, uuid.UUID) and await db.get(Vendor, bought_at) is None:
        raise ApiError(404, "not_found", "No such vendor.")
    page = await db.scalar(
        select(MakerPage).where(MakerPage.canonical_url == found["url"]).with_for_update()
    )
    if page is None:
        page = MakerPage(id=new_id(), canonical_url=found["url"])
        db.add(page)
    price = found["price"]
    page.maker_name = found["name"]
    page.product_id = product.id
    if bought_at != "keep":
        page.bought_at_vendor_id = bought_at
    page.price_amount = Decimal(price["amount"]) if price else None
    page.price_qty = Decimal(price["qty"]) if price else None
    page.price_unit = price["unit"] if price else None
    page.last_captured_at = now
    await db.flush()


async def pages_of(db: AsyncSession, product_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(MakerPage, Vendor)
        .outerjoin(Vendor, Vendor.id == MakerPage.bought_at_vendor_id)
        .where(MakerPage.product_id == product_id)
        .order_by(MakerPage.last_captured_at.desc())
    )
    return [
        {
            "name": page.maker_name,
            "url": page.canonical_url,
            "price": {"amount": page.price_amount, "qty": page.price_qty, "unit": page.price_unit}
            if page.price_amount is not None
            else None,
            "bought_at": _named(store),
            "last_captured_at": page.last_captured_at,
        }
        for page, store in rows.all()
    ]
