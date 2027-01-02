"""The receipt capture app's own routes (docs/spec/19, 6A). Receipts themselves
go to ``POST /receipts``, as every upload does."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import Response

from app.api.deps import CurrentUser, DbSession, scoped_user
from app.models import AppUser
from app.schemas.capture import (
    CaptureDecidedStore,
    CaptureHelloIn,
    CaptureHelloOut,
    CapturePhoneIn,
    CapturePhoneOut,
    CaptureStoreList,
    CaptureStoreOut,
)
from app.schemas.identity import ApiTokenOut
from app.services import capture, store_proposals

router = APIRouter(prefix="/capture", tags=["capture"])


@router.get(
    "/stores",
    response_model=CaptureStoreList,
    responses={304: {"description": "Nothing changed since the ETag in If-None-Match"}},
)
async def list_stores(
    request: Request,
    user: Annotated[AppUser, Depends(scoped_user("receipts:capture"))],
    db: DbSession,
) -> Response:
    """Every store a receipt can be filed under, in one answer, with an ETag.

    It also says where else this server can be found, which a phone keeps for the day
    the router gives the server another address, and what became of the new stores
    this user's phones reported.
    """
    body = (
        CaptureStoreList(
            items=[
                CaptureStoreOut(
                    id=s.id,
                    vendor_name=s.vendor.name,
                    location_name=s.name,
                    lat=s.place.lat,
                    lon=s.place.lon,
                    parent_location_id=s.parent_location_id,
                )
                for s in await capture.stores(db)
            ],
            decided=[
                CaptureDecidedStore(
                    new_store_id=p.client_id,
                    outcome=p.status,
                    vendor_location_id=p.vendor_location_id,
                )
                for p in await store_proposals.decided(db, user)
            ],
            addresses=capture.known_addresses(),
        )
        .model_dump_json()
        .encode()
    )
    etag = capture.etag_for(body)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if capture.etag_matches(request.headers.get("If-None-Match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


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
