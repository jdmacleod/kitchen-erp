"""Whether a purchase in review may be a receipt already read (04, 2H; #602)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.same_receipt import NotTheSame, SameReceipt, SameReceiptList
from app.services import same_receipt

router = APIRouter(tags=["purchases"])


@router.get("/purchases/{purchase_id}/same-receipt", response_model=SameReceiptList)
async def list_matches(purchase_id: uuid.UUID, _: CurrentUser, db: DbSession) -> SameReceiptList:
    found = await same_receipt.matches(db, purchase_id)
    return SameReceiptList(items=[SameReceipt(**m) for m in found])


@router.post("/purchases/{purchase_id}/not-the-same", response_model=SameReceiptList)
async def not_the_same(
    purchase_id: uuid.UUID, payload: NotTheSame, user: CurrentUser, db: DbSession
) -> SameReceiptList:
    found = await same_receipt.not_the_same(db, user, purchase_id, payload.other_id)
    return SameReceiptList(items=[SameReceipt(**m) for m in found])
