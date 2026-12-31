"""The products helper contract (04, 2N).

The helper's routes are the only ones a ``products:read`` or ``products:suggest``
token reaches; every other route refuses it (default-deny, as in 1F). The
person's routes ask for a lookup and decide refreshed posted prices.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, DbSession, scoped_user, token_id
from app.api.product_photos import _read
from app.models import AppUser
from app.schemas.lookups import (
    AnswerOut,
    FlyerReported,
    HelperStatus,
    LookupQueue,
    LookupRequestOut,
    PriceChangeBatch,
    PriceChangeBatchOut,
    PriceChangeDecided,
    PriceChangeDecision,
    PriceChangeList,
    PriceChangeRows,
    PricesReported,
    ProductPageLookUp,
)
from app.schemas.product_photos import ProductPhotoOut
from app.services import flyers, lookups, posted_price_changes

router = APIRouter(tags=["products helper"])

HelperReader = Annotated[AppUser, Depends(scoped_user("products:read"))]
HelperWriter = Annotated[AppUser, Depends(scoped_user("products:suggest"))]


# --- the helper (products:read, products:suggest) ------------------------------------------


@router.get("/lookup-requests", response_model=LookupQueue)
async def lookup_queue(_: HelperReader, db: DbSession) -> LookupQueue:
    """Open lookup requests, oldest first: the one thing products:read may read.

    A flyer request carries its source and ad week (18, 2U).
    """
    return LookupQueue(items=await flyers.queue_items(db))


@router.get("/lookup-requests/{request_id}/original", response_class=FileResponse)
async def lookup_original(request_id: uuid.UUID, _: HelperReader, db: DbSession) -> FileResponse:
    """A photo's original, only through an open cutout request for it."""
    path = await lookups.cutout_original(db, request_id)
    media_type = "image/png" if path.suffix == ".png" else "image/jpeg"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.post("/lookup-requests/{request_id}/mask", response_model=ProductPhotoOut)
async def lookup_mask(
    request_id: uuid.UUID,
    request: Request,
    _: HelperWriter,
    db: DbSession,
    mask: Annotated[UploadFile, File(description="single-channel PNG, the photo's size")],
) -> ProductPhotoOut:
    """A cutout mask for an open cutout request; the photo gets cutout_source = tool."""
    image = await lookups.answer_cutout(db, token_id(request), request_id, await _read(mask))
    return ProductPhotoOut.model_validate(image)


@router.post("/lookup-answers", response_model=AnswerOut)
async def lookup_answer(request: Request, _: HelperWriter, db: DbSession) -> AnswerOut:
    """An answer in ``kitchen-erp-products/1``. Refused answers are recorded too."""
    body = lookups.parse_body(await request.body())
    outcome, proposal_id = await lookups.answer(db, token_id(request), body)
    return AnswerOut(outcome=outcome, proposal_id=proposal_id)  # type: ignore[arg-type]


@router.post("/listing-price-changes", response_model=PricesReported)
async def report_listing_prices(request: Request, _: HelperWriter, db: DbSession) -> PricesReported:
    """Posted prices that changed; each waits for a person before it is recorded."""
    body = lookups.parse_body(await request.body())
    return PricesReported(added=await lookups.report_prices(db, token_id(request), body))


@router.post("/flyer-reports", response_model=FlyerReported)
async def report_flyer(request: Request, _: HelperWriter, db: DbSession) -> FlyerReported:
    """A store's weekly circular, read (18, 2U): its run and the offers that matter."""
    body = lookups.parse_body(await request.body())
    out = await flyers.record_report(db, token_id(request), body)
    return FlyerReported(
        run_id=out.run_id,
        status=out.status,  # type: ignore[arg-type]
        offered=out.offered,
        relevant=out.relevant,
        offer_ids=out.offer_ids,
    )


# --- people -------------------------------------------------------------------------------


@router.get("/products-helper", response_model=HelperStatus)
async def products_helper(_: CurrentUser, db: DbSession) -> HelperStatus:
    return HelperStatus(configured=await lookups.helper_configured(db))


@router.post("/product-proposals/{proposal_id}/look-up", response_model=LookupRequestOut)
async def look_up(proposal_id: uuid.UUID, user: CurrentUser, db: DbSession) -> LookupRequestOut:
    """ "Look this up online": hand the proposal's barcode or page to the helper."""
    return LookupRequestOut.model_validate(await lookups.ask_for_proposal(db, user, proposal_id))


@router.post("/products/{product_id}/look-up", response_model=LookupRequestOut)
async def look_up_product_page(
    product_id: uuid.UUID, payload: ProductPageLookUp, user: CurrentUser, db: DbSession
) -> LookupRequestOut:
    """A page pasted in Add product or on a product's page, the product's barcode, or
    (``by_name``) its brand, name and size: the lookup helper reads it (2M, 2N, #184)."""
    request = await lookups.ask_for_product_page(
        db, user, product_id, payload.page_url, by_name=payload.by_name
    )
    return LookupRequestOut.model_validate(request)


@router.get("/listing-price-changes", response_model=PriceChangeList)
async def price_changes(_: CurrentUser, db: DbSession) -> PriceChangeList:
    return PriceChangeList(items=await posted_price_changes.pending(db))  # type: ignore[arg-type]


@router.get("/listing-price-changes/rows", response_model=PriceChangeRows)
async def price_change_rows(_: CurrentUser, db: DbSession) -> PriceChangeRows:
    """The waiting changes, one row per product and vendor (#591)."""
    return PriceChangeRows(items=await posted_price_changes.rows(db))  # type: ignore[arg-type]


@router.post("/listing-price-changes/decide", response_model=PriceChangeBatchOut)
async def decide_price_changes(
    payload: PriceChangeBatch, user: CurrentUser, db: DbSession
) -> PriceChangeBatchOut:
    """Record or reject the changes named, and no others: one that arrived since the
    page loaded waits for its own look (#591)."""
    out = await posted_price_changes.decide_many(
        db,
        user,
        {c.id: c.vendor_location_id for c in payload.changes},
        accept=payload.action == "record",
    )
    return PriceChangeBatchOut(decided=out.decided, skipped=out.skipped)  # type: ignore[arg-type]


@router.post("/listing-price-changes/{change_id}/accept", response_model=PriceChangeDecided)
async def accept_price_change(
    change_id: uuid.UUID, payload: PriceChangeDecision, user: CurrentUser, db: DbSession
) -> PriceChangeDecided:
    change = await lookups.decide_price_change(
        db, user, change_id, accept=True, vendor_location_id=payload.vendor_location_id
    )
    return PriceChangeDecided.model_validate(change)


@router.post("/listing-price-changes/{change_id}/reject", response_model=PriceChangeDecided)
async def reject_price_change(
    change_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> PriceChangeDecided:
    change = await lookups.decide_price_change(db, user, change_id, accept=False)
    return PriceChangeDecided.model_validate(change)
