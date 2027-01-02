"""The receipt capture app's own routes (docs/spec/19, 6A). Receipts themselves
go to ``POST /receipts``, as every upload does."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import Response

from app.api.deps import CurrentUser, DbSession, scoped_user
from app.api.etag import NOT_MODIFIED, kept_answer
from app.models import AppUser
from app.schemas.capture import (
    CaptureHelloIn,
    CaptureHelloOut,
    CapturePhoneIn,
    CapturePhoneOut,
    CaptureStoreList,
    CaptureStoreOut,
)
from app.schemas.identity import ApiTokenOut
from app.services import capture

router = APIRouter(prefix="/capture", tags=["capture"])


@router.get("/stores", response_model=CaptureStoreList, responses=NOT_MODIFIED)
async def list_stores(
    request: Request,
    _: Annotated[AppUser, Depends(scoped_user("receipts:capture"))],
    db: DbSession,
) -> Response:
    """Every store a receipt can be filed under, in one answer, with an ETag.

    It also says where else this server can be found, which a phone keeps for the day
    the router gives the server another address.
    """
    items = [
        CaptureStoreOut(
            id=s.id,
            vendor_name=s.vendor.name,
            location_name=s.name,
            lat=s.place.lat,
            lon=s.place.lon,
            parent_location_id=s.parent_location_id,
        )
        for s in await capture.stores(db)
    ]
    return kept_answer(request, CaptureStoreList(items=items, addresses=capture.known_addresses()))


@router.post("/hello", response_model=CaptureHelloOut)
async def hello(payload: CaptureHelloIn, db: DbSession) -> CaptureHelloOut:
    """Proves to a phone that this is its server, before it sends its token.

    Open to anyone, because the phone must ask before it says who it is. This
    stops accidents on a network with the same addresses, not someone listening.
    """
    return CaptureHelloOut(proof=await capture.prove(db, payload.token_id, payload.nonce))


@router.post("/phones", response_model=CapturePhoneOut, status_code=status.HTTP_201_CREATED)
async def connect_phone(
    payload: CapturePhoneIn, user: CurrentUser, db: DbSession, response: Response
) -> CapturePhoneOut:
    """Makes a phone's token and the QR code that carries it, shown once.

    Takes no Idempotency-Key: a kept answer would keep the token in the clear. A
    repeat makes a second token, listed with the others and revoked there.
    """
    response.headers["Cache-Control"] = "no-store"
    token, code = await capture.connect_phone(db, user, payload.name, payload.address)
    return CapturePhoneOut(
        token=ApiTokenOut.model_validate(token), address=payload.address, code=code
    )
