"""Product proposals (04, 2L): read, edit, accept, reject."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.catalog import proposals as merging
from app.models import ProductCapture, ProductProposal
from app.schemas.catalog import HouseBrandOut
from app.schemas.geo import BrandFamilyRef
from app.schemas.product_photos import ProductPhotoOut
from app.schemas.proposals import (
    AcceptIn,
    BrandCheckIn,
    BrandCheckOut,
    CaptureOut,
    ClipMatchList,
    MakerPageList,
    MatchUndone,
    ProductJobOut,
    ProposalEditIn,
    ProposalList,
    ProposalOut,
    ProposalSummary,
    SizeIn,
)
from app.services import (
    brand_check,
    brands,
    clip_undo,
    identify_queue,
    lookups,
    maker_pages,
    page_sizes,
    product_short_names,
    product_updates,
    proposals,
    waiting_lines,
)

router = APIRouter(tags=["product proposals"])


async def proposal_out(db: AsyncSession, proposal: ProductProposal) -> ProposalOut:
    capture = await db.get(ProductCapture, proposal.capture_id) if proposal.capture_id else None
    return ProposalOut(
        id=proposal.id,
        kind=proposal.kind,  # type: ignore[arg-type]
        status=proposal.status,  # type: ignore[arg-type]
        product_id=proposal.product_id,
        capture=CaptureOut.model_validate(capture) if capture else None,
        fields=proposal.fields,  # type: ignore[arg-type]
        whats_new=await product_updates.whats_new(db, proposal),
        match=proposal.match,
        candidates=await proposals.candidates_of(db, proposal),  # type: ignore[arg-type]
        look_alikes=[
            {"id": other.id, "title": merging.value(other.fields, "title")}
            for other in (await proposals.look_alikes(db)).get(proposal.id, [])
        ]
        if proposal.status == "pending"
        else [],  # type: ignore[arg-type]
        listing=proposal.listing,
        vendor=await proposals.vendor_context(db, proposal),  # type: ignore[arg-type]
        maker=await maker_pages.of_proposal(db, proposal),  # type: ignore[arg-type]
        sizes=page_sizes.listed(capture),  # type: ignore[arg-type]
        chosen_size=proposal.chosen_size,
        price=proposal.price,
        photos=[
            ProductPhotoOut.model_validate(p) for p in await proposals.photos_of(db, proposal.id)
        ],
        jobs=[ProductJobOut.model_validate(j) for j in await proposals.jobs_of(db, proposal)],
        reading=await proposals.reading_of(db, proposal),  # type: ignore[arg-type]
        lookup=await lookups.request_for_proposal(db, proposal.id),  # type: ignore[arg-type]
        house_brand=(house := await _house_brand(db, proposal)),
        barcode_families=[] if house else await _barcode_families(db, proposal),
        decided_at=proposal.decided_at,
        result=proposal.result,
        created_at=proposal.created_at,
        short_title=await product_short_names.for_proposal(db, proposal.fields),
        for_lines=await identify_queue.lines_for(db, proposal),  # type: ignore[arg-type]
    )


async def _house_brand(db: AsyncSession, proposal: ProductProposal) -> HouseBrandOut | None:
    brand = merging.value(proposal.fields, "brand")
    found = await brands.find_brand(db, str(brand)) if brand else None
    return HouseBrandOut.model_validate(found) if found else None


async def _barcode_families(db: AsyncSession, proposal: ProductProposal) -> list[BrandFamilyRef]:
    gtin = merging.value(proposal.fields, "gtin")
    found = await brands.families_by_barcode(db, str(gtin) if gtin else None)
    return [BrandFamilyRef.model_validate(f) for f in found]


@router.get("/product-proposals", response_model=ProposalList)
async def list_proposals(
    _: CurrentUser, db: DbSession, limit: int = Query(50, ge=1, le=200)
) -> ProposalList:
    """Pending proposals, oldest first, with the counts the inbox shows."""
    items = []
    alike = await proposals.look_alikes(db)
    for p in await proposals.list_pending(db, limit):
        capture = await db.get(ProductCapture, p.capture_id) if p.capture_id else None
        items.append(
            ProposalSummary(
                id=p.id,
                kind=p.kind,  # type: ignore[arg-type]
                status=p.status,  # type: ignore[arg-type]
                title=merging.value(p.fields, "title"),
                brand=merging.value(p.fields, "brand"),
                channel=capture.channel if capture else None,  # type: ignore[arg-type]
                has_conflict=bool(merging.has_conflict(p.fields)),
                look_alikes=[other.id for other in alike.get(p.id, [])],
                created_at=p.created_at,
            )
        )
    return ProposalList(items=items, counts=await proposals.pending_counts(db))


@router.get("/product-proposals/{proposal_id}", response_model=ProposalOut)
async def get_proposal(proposal_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ProposalOut:
    """A proposal with its fields, sources, alternatives, matches, photos and jobs."""
    return await proposal_out(db, await proposals.get_proposal(db, proposal_id))


@router.patch("/product-proposals/{proposal_id}", response_model=ProposalOut)
async def edit_proposal(
    proposal_id: uuid.UUID, payload: ProposalEditIn, _: CurrentUser, db: DbSession
) -> ProposalOut:
    """Set fields as a person; a new GTIN may supersede another pending proposal."""
    return await proposal_out(db, await proposals.edit(db, proposal_id, payload.edits))


@router.put("/product-proposals/{proposal_id}/size", response_model=ProposalOut)
async def choose_size(
    proposal_id: uuid.UUID, payload: SizeIn, _: CurrentUser, db: DbSession
) -> ProposalOut:
    """Say which size of a maker's page is bought: only its details are then offered."""
    return await proposal_out(
        db, await page_sizes.choose(db, proposal_id, payload.size, payload.count)
    )


@router.post("/product-proposals/{proposal_id}/brand-check", response_model=BrandCheckOut)
async def check_brand(
    proposal_id: uuid.UUID, payload: BrandCheckIn, _: CurrentUser, db: DbSession
) -> BrandCheckOut:
    """What accepting as a new product would do with the brand (03, 1H). Saves nothing."""
    return BrandCheckOut.model_validate(
        await brand_check.of_proposal(db, proposal_id, payload.model_dump())
    )


@router.post("/product-proposals/{proposal_id}/accept", response_model=ProposalOut)
async def accept_proposal(
    proposal_id: uuid.UUID, payload: AcceptIn, user: CurrentUser, db: DbSession
) -> ProposalOut:
    """Create or update the product, its codes, listing, photos and posted price, together."""
    # A store that wasn't mentioned is not the same as none.
    unsaid = {"bought_at_vendor_id"} - payload.model_fields_set
    data = proposals.AcceptInput(**payload.model_dump(exclude={"match_lines"} | unsaid))
    accepted = await proposals.accept(db, user, proposal_id, data)
    if accepted.product_id:
        # Proposals clipped before this product existed now see it (2P).
        await proposals.rematch_pending(db, accepted.product_id)
        if (accepted.result or {}).get("identifiers"):
            # Receipt lines that print the new code and wait in the queue resolve now. Not
            # the ones it was clipped for: they are declined, or matched and recorded below.
            own = await identify_queue.lines_of(db, accepted)
            await waiting_lines.match_waiting(db, user, accepted.product_id, skip=own)
        # Clipped for waiting receipt lines: they are this product now (2D).
        if payload.match_lines:
            await identify_queue.identify_for_proposal(db, user, accepted)
        accepted = await proposals.get_proposal(db, proposal_id)
    return await proposal_out(db, accepted)


@router.post("/product-proposals/{proposal_id}/undo-match", response_model=MatchUndone)
async def undo_match(proposal_id: uuid.UUID, user: CurrentUser, db: DbSession) -> MatchUndone:
    """Return the lines its clip identified to To identify, void their prices and forget
    the wording; the product stays (#684)."""
    return MatchUndone(lines=await clip_undo.undo(db, user, proposal_id))


@router.get("/products/{product_id}/clip-matches", response_model=ClipMatchList)
async def clip_matches(product_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ClipMatchList:
    """The product's matches from clipped pages that can still be undone."""
    return ClipMatchList(items=await clip_undo.matches_of(db, product_id))  # type: ignore[arg-type]


@router.get("/products/{product_id}/maker-pages", response_model=MakerPageList)
async def product_maker_pages(
    product_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> MakerPageList:
    """The product's pages on its maker's site. Their prices are for reference only."""
    return MakerPageList(items=await maker_pages.pages_of(db, product_id))  # type: ignore[arg-type]


@router.post("/product-proposals/{proposal_id}/reject", response_model=ProposalOut)
async def reject_proposal(proposal_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ProposalOut:
    return await proposal_out(db, await proposals.reject(db, user, proposal_id))
