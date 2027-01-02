"""Captured vendor pages (04, 2M): the bookmarklet's clip and a pasted address.

```
POST /product-captures ─▶ vendor (chosen, or matched by the page's host) ─▶ listing key
                       ─▶ generic ladder now (structured data, meta, address)
                       ─▶ capture + proposal (+ the photos the browser could read)
                       ─▶ extract job: retailer adapters, then the model over the page text
```

Nothing here fetches anything: the page, its text and any images arrive from the
person's own browser, and image addresses are only kept (non-negotiable 9).
"""

from __future__ import annotations

import base64
import binascii
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import extract as ladder
from app.catalog import proposals as merging
from app.catalog import sizes
from app.catalog.listings import canonical_url
from app.core.errors import ApiError
from app.core.ids import new_id
from app.core.logging import get_logger
from app.ingest.errors import IngestError, ModelUnavailable
from app.models import (
    AppUser,
    Product,
    ProductCapture,
    ProductImage,
    ProductJob,
    ProductProposal,
)
from app.models.geo import Vendor
from app.services import (
    identify_queue,
    line_words,
    lookups,
    maker_pages,
    page_reading,
    plugins,
    product_photos,
    proposals,
    vendor_pages,
)
from app.services.product_photos import PhotoUpload

log = get_logger(__name__)

MAX_PAGE_TEXT = 200 * 1024
MAX_STRUCTURED = 200 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 4
MODEL_TEXT_CHARS = 12_000
MAX_ATTEMPTS = 3


@dataclass
class PageCapture:
    page_url: str
    channel: str = "clip"
    canonical_url: str | None = None
    title: str | None = None
    meta: dict[str, str] = field(default_factory=dict)
    structured_data: list[str] = field(default_factory=list)
    dom_text: str = ""
    image_urls: list[str] = field(default_factory=list)
    images: list[tuple[str, str]] = field(default_factory=list)  # (address, base64)
    vendor_id: uuid.UUID | None = None
    without_store: bool = False
    # (vendor_id, raw_text_norm): the To identify group it was clipped for (04, 2D).
    for_lines: tuple[uuid.UUID, str] | None = None
    not_for_lines: tuple[uuid.UUID, str] | None = None
    # Who makes it, when a person says the page is the maker's own (#683).
    maker: str | None = None


def check_sizes(data: PageCapture) -> list[tuple[str, bytes]]:
    """Refuse a page that is too large, naming the field (criterion 84); decode its images,
    each with its address."""
    if len(data.dom_text.encode()) > MAX_PAGE_TEXT:
        raise ApiError(
            413, "payload_too_large", "This page is too large to save.", {"field": "dom_text"}
        )
    if sum(len(b.encode()) for b in data.structured_data) > MAX_STRUCTURED:
        raise ApiError(
            413,
            "payload_too_large",
            "This page's product data is too large to save.",
            {"field": "structured_data"},
        )
    decoded = []
    for address, encoded in data.images[:MAX_IMAGES]:
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ApiError(422, "validation_error", "An image is not base64.") from None
        if len(raw) > MAX_IMAGE_BYTES:
            raise ApiError(413, "payload_too_large", "An image is over 5 MB.", {"field": "images"})
        decoded.append((address, raw))
    return decoded


# A page's vendor, listing and posted price live in vendor_pages, which the lookup
# helper's answers use too.
match_vendor = vendor_pages.match_vendor
listing_for_page = vendor_pages.listing_for_page


@dataclass
class AddressPreview:
    vendor: Vendor | None
    canonical_url: str
    title: str | None
    item_number: str | None
    # The catalog product this page, its item number or its barcode already names (2P).
    known: dict[str, Any] | None = None
    # The maker a person said this site belongs to (#683).
    maker: str | None = None


async def preview(db: AsyncSession, page_url: str) -> AddressPreview:
    """What an address alone says: its vendor, title and item number, and the catalog
    product it already names (2P). No request is made."""
    try:
        canonical, _ = canonical_url(page_url)
    except ValueError:
        raise ApiError(422, "invalid_url", "That is not a web address.") from None
    vendor = await match_vendor(db, page_url)
    found = ladder.from_address(page_url).candidates
    if vendor is None:
        found.append(merging.Candidate("url", canonical, "address"))
    fields = merging.merge(found)
    listing = {"vendor_id": str(vendor.id), "canonical_url": canonical} if vendor else None
    known = None
    if strong := await proposals.strong_match(db, fields, listing):
        product = await db.get(Product, uuid.UUID(strong["product_id"]))
        if product is not None and product.active:
            known = {"product_id": product.id, "name": product.name, "reason": strong["reason"]}
    return AddressPreview(
        vendor=vendor,
        canonical_url=canonical,
        title=merging.value(fields, "title"),
        item_number=merging.value(fields, "item_number"),
        known=known,
        maker=None if vendor else await maker_pages.site_name(db, page_url),
    )


_price = vendor_pages.posted_price


def listing_from_fields(listing: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    """The listing's title and store number follow the merged fields, which already rank a
    person's edit first; the address is the last resort for a title."""
    return {
        **listing,
        "title": merging.value(fields, "title") or listing["canonical_url"],
        "vendor_sku": merging.value(fields, "item_number"),
    }


def page_evidence(
    data: PageCapture, vendor: Vendor | None, maker: str | None = None
) -> ladder.PageEvidence:
    """What the page's own data, tags, address and tab title say about the product."""
    evidence = ladder.extract(
        data.page_url,
        meta=data.meta,
        structured_data=data.structured_data,
        vendor_name=vendor.name if vendor else maker,
    )
    names = ladder.site_names(data.page_url, data.meta, vendor.name if vendor else maker)
    # A tab title like "Product Detail" names the page, not the product: it is no title,
    # so the adapter's or the model's name can win later.
    if data.title and not ladder.placeholder_title(data.title[:200], names):
        title = ladder.clean_title(data.title[:200], names)
        evidence.candidates.append(merging.Candidate("title", title, "page_meta"))
    return evidence


async def line_check(db: AsyncSession, data: PageCapture) -> tuple[str | None, bool]:
    """The page's title, and whether it has a word in common with the lines it is for.
    Nothing is saved."""
    check_sizes(data)
    assert data.for_lines is not None  # the schema requires it  # noqa: S101
    fields = merging.merge(page_evidence(data, await match_vendor(db, data.page_url)).candidates)
    texts = [merging.value(fields, name) for name in identify_queue.PAGE_WORDS]
    maker = await maker_pages.site_name(db, data.page_url)
    return texts[0], await line_words.page_shares_a_word(db, *data.for_lines, [*texts, maker])


async def _whose(db: AsyncSession, data: PageCapture) -> tuple[Vendor | None, str | None]:
    """The store, or the maker, whose page it is: as the person says, else as its address
    says. What they say of a maker's site is remembered for its next page (#683)."""
    vendor = None
    if data.vendor_id is not None:
        vendor = await db.get(Vendor, data.vendor_id)
        if vendor is None:
            raise ApiError(404, "not_found", "No such vendor.")
    elif not data.without_store:
        vendor = await match_vendor(db, data.page_url)
    if vendor is not None and data.maker is not None:
        raise ApiError(422, "vendor_page", f"This page is on {vendor.name}'s site.")
    not_maker = vendor is not None or data.without_store
    maker = await maker_pages.settle_site(db, data.page_url, maker=data.maker, not_maker=not_maker)
    return vendor, maker


def _link_lines(proposal: ProductProposal, data: PageCapture) -> None:
    """The waiting lines a pending page is for. The same page clipped again for other
    lines: the latest win. Clipped again without them: they are let go (#684)."""
    if proposal.status != "pending":
        return
    linked = (proposal.for_vendor_id, proposal.for_raw_text_norm)
    if data.for_lines is not None:
        proposal.for_vendor_id, proposal.for_raw_text_norm = data.for_lines
    elif data.not_for_lines is not None and linked == data.not_for_lines:
        proposal.for_vendor_id = proposal.for_raw_text_norm = None


async def capture_page(  # noqa: C901
    db: AsyncSession, user: AppUser, data: PageCapture
) -> proposals.CaptureResult:
    # The page's images are evidence the browser happened to read, not uploads: one it
    # read but can't be stored (a logo in SVG, say) is skipped and noted, never a
    # reason to lose the page.
    images: list[bytes] = []
    skipped: list[dict[str, str]] = []
    for address, raw in check_sizes(data):
        reason = product_photos.unusable(raw)
        if reason is None:
            images.append(raw)
        else:
            skipped.append({"url": address, "reason": reason})
    try:
        canonical, store_ref = canonical_url(data.page_url, data.canonical_url)
    except ValueError:
        raise ApiError(422, "invalid_url", "That is not a web address.") from None
    vendor, maker = await _whose(db, data)
    listed: list[sizes.Size] = []
    evidence = page_evidence(data, vendor, maker)
    if maker is not None:
        await maker_pages.one_at_a_time(db, canonical)
        listed = maker_pages.listed_on(data.page_url, data.structured_data, data.meta, maker)
        evidence.candidates = maker_pages.as_maker(evidence.candidates, maker, canonical, listed)
    fields = merging.merge(evidence.candidates)
    listing = None
    if vendor is not None:
        listing = {
            "vendor_id": str(vendor.id),
            "canonical_url": canonical,
            "title": merging.value(fields, "title") or canonical,
            "vendor_sku": merging.value(fields, "item_number"),
            "store_ref": store_ref,
        }
    payload = {
        "page_url": data.page_url,
        "canonical_url": data.canonical_url,
        "title": data.title,
        "meta": data.meta,
        "structured_data": data.structured_data,
        "image_urls": (data.image_urls + evidence.images)[: ladder.MAX_IMAGES],
        "dom_text": data.dom_text,
        "vendor_id": str(vendor.id) if vendor else None,
    }
    if maker is not None:
        payload["maker"] = maker
    if skipped:
        payload["images_skipped"] = skipped
        log.info("clip images skipped", extra={"count": len(skipped)})
    result = await proposals.create_capture(
        db,
        user=user,
        channel=data.channel,
        payload=payload,
        evidence=proposals.Evidence(
            candidates=evidence.candidates,
            listing=listing,
            # A page without a store keeps its product details, but no price (2M).
            price=_price(fields) if listing else None,
        ),
        source_url=data.page_url,
        commit=False,
    )
    if result.created:
        if maker is not None:
            if sizes.asks(listed) and (size := sizes.settled(listed)):
                result.proposal.chosen_size = size.key
            await maker_pages.supersede_older(db, result.proposal, canonical)
        if images:
            await product_photos.add_photos(
                db,
                None,
                [PhotoUpload(raw) for raw in images],
                proposal_id=result.proposal.id,
                vendor_id=vendor.id if vendor else None,
                source_kind="manufacturer" if maker else "vendor_listing",
                commit=False,
            )
        if data.dom_text.strip() or plugins.adapters():
            db.add(ProductJob(id=new_id(), kind="extract", product_capture_id=result.capture.id))
        if not images and data.image_urls and not plugins.adapters():
            # The browser could read none of the page's images, or none that can be
            # stored: the helper may fetch them. With adapters installed the extract
            # job decides, since an adapter may know which images are this product's.
            await lookups.queue_page_images(db, result.proposal, data.image_urls)
    _link_lines(result.proposal, data)
    await db.commit()
    await db.refresh(result.proposal)
    return result


# --- the extract job ---------------------------------------------------------------


async def _queue_page_photos(
    db: AsyncSession, proposal: ProductProposal, capture: ProductCapture, adapted: plugins.Run
) -> int:
    """The photos the helper may fetch for a clip, unless the proposal already has one.

    An adapter that named the page's own photos decides alone, even when it found
    none: the page's other images are other products' or a placeholder, and offering
    them put a neighbour's picture on the proposal (QA 2026-10-13). Otherwise the
    adapter's photos come first, then the images the clip window collected.
    Nothing is fetched here.
    """
    photos = select(func.count()).where(ProductImage.proposal_id == proposal.id)
    if await db.scalar(photos):
        return 0
    if adapted.own_photos:
        urls = adapted.images
    else:
        page_images = capture.payload.get("image_urls") or []
        urls = adapted.images + [u for u in page_images if u not in adapted.images]
    return await lookups.queue_page_images(db, proposal, urls)


async def run_job(db: AsyncSession, job: ProductJob) -> None:  # noqa: C901, PLR0915
    """Retailer adapters, then the model over the page text; each only adds candidates.

    The model is told the product's name when the page or an adapter gives one, and
    asked only about that product (issue 281, ``page_reading``).
    """
    started = time.monotonic()
    capture = await db.get(ProductCapture, job.product_capture_id)
    proposal = (
        await db.execute(
            select(ProductProposal).where(ProductProposal.capture_id == job.product_capture_id)
        )
    ).scalar_one_or_none()
    output: dict[str, Any] = {"path": "page"}
    if capture is None or proposal is None or proposal.status != "pending":
        output["skipped"] = "proposal decided"
        await product_photos.record(db, job, started, output)
        job.status = "done"
        await db.commit()
        return
    page = {k: capture.payload.get(k) for k in ("page_url", "canonical_url", "title", "meta")}
    page["structured_data"] = capture.payload.get("structured_data") or []
    page["dom_text"] = capture.payload.get("dom_text") or ""
    adapted = plugins.run(page)
    found = adapted.candidates
    output["adapters"] = adapted.records
    queued = await _queue_page_photos(db, proposal, capture, adapted)
    if queued:
        output["images_queued"] = queued
    text = page["dom_text"].strip()
    title = page_reading.page_title([*merging.candidates_of(proposal.fields), *found])
    await db.commit()  # before any model call (F11-2)
    if text:
        try:
            found.extend(await page_reading.read_page(text[:MODEL_TEXT_CHARS], title))
        except ModelUnavailable as exc:
            if job.attempts < MAX_ATTEMPTS:
                job.status = "pending"
                job.last_error = exc.code
                await product_photos.record(db, job, started, {**output, "error": exc.code})
                await db.commit()
                return
            output["error"] = exc.code
        except IngestError as exc:
            output["error"] = exc.code
    if sizes.asks(maker_pages.sizes_of(capture)):
        # Read off the whole page, so which size these belong to can't be told.
        found = [c for c in found if c.field not in sizes.SIZED]
    if found:
        proposal = await proposals.get_proposal(db, proposal.id, lock=True)
        if proposal.status == "pending":
            fields = merging.merge([*merging.candidates_of(proposal.fields), *found])
            changes: dict[str, Any] = {
                "fields": fields,
                "match": await proposals.match_catalog(db, fields, proposal.listing),
            }
            if proposal.listing:
                changes["price"] = _price(fields)
                changes["listing"] = listing_from_fields(proposal.listing, fields)
            await proposals.write_proposal(db, proposal, **changes)
        output["fields"] = sorted({c.field for c in found})
    # Still no price: the store may keep it in a script the clip never sends (helper reads it).
    proposal = await proposals.get_proposal(db, proposal.id, lock=True)
    if await lookups.queue_page_for_price(db, proposal):
        output["page_lookup"] = True
    elif proposal.price is None and proposal.status == "pending":
        blocked = await lookups.page_lookup_blocked(db, proposal)
        if blocked in ("capture_only", "paused"):
            output["page_lookup_skipped"] = blocked
    await product_photos.record(db, job, started, output)
    job.status = "done"
    job.last_error = output.get("error")
    await db.commit()
