"""What a person decides about a new store a phone reported (docs/spec/19, 6D).

"Add store" is the only way a proposal becomes a vendor or a location
(non-negotiable 8). "This is {store}" and "Not a store" write neither. A proposal
whose receipts were all given a store by hand closes by itself.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError
from app.models import AppUser, IngestJob, Purchase, ReceiptDocument, StoreProposal
from app.models.geo import Vendor, VendorLocation
from app.models.store_proposals import PROPOSAL_OPEN
from app.services import capture, geo, store_filling
from app.services.store_proposals import close_as, give_store


@dataclass(frozen=True)
class WaitingReceipt:
    document_id: uuid.UUID
    purchase_id: uuid.UUID | None
    # When it was bought, when the receipt says; otherwise when it was scanned.
    at: datetime


@dataclass(frozen=True)
class WaitingStore:
    proposal: StoreProposal
    receipts: list[WaitingReceipt]
    vendor: Vendor | None
    location: VendorLocation | None


_kept = IngestJob.status != "discarded"
# No store yet: still being read, unreadable, or a draft without one.
_storeless = or_(
    IngestJob.purchase_id.is_(None),
    (Purchase.vendor_location_id.is_(None)) & (Purchase.status != "voided"),
)


def _receipts(*where: Any) -> Any:
    return (
        select(ReceiptDocument, IngestJob, Purchase)
        .join(IngestJob, IngestJob.receipt_document_id == ReceiptDocument.id)
        .outerjoin(Purchase, Purchase.id == IngestJob.purchase_id)
        .where(*where)
        .order_by(ReceiptDocument.created_at, ReceiptDocument.id)
    )


def _needed() -> Any:
    """Whether a receipt of the proposal still has no store."""
    document, job, purchase = aliased(ReceiptDocument), aliased(IngestJob), aliased(Purchase)
    return (
        select(document.id)
        .join(job, job.receipt_document_id == document.id)
        .outerjoin(purchase, purchase.id == job.purchase_id)
        .where(
            document.store_proposal_id == StoreProposal.id,
            job.status != "discarded",
            or_(
                job.purchase_id.is_(None),
                purchase.vendor_location_id.is_(None) & (purchase.status != "voided"),
            ),
        )
        .exists()
    )


async def waiting(db: AsyncSession) -> list[WaitingStore]:
    """Proposals ready for a person, oldest first, each with what it may already be."""
    rows = await db.execute(
        select(StoreProposal)
        .where(StoreProposal.status == "ready", _needed())
        .order_by(StoreProposal.created_at, StoreProposal.id)
    )
    out = []
    for proposal in rows.scalars().all():
        held = await db.execute(
            _receipts(ReceiptDocument.store_proposal_id == proposal.id, _kept, _storeless)
        )
        known = await store_filling.known_store(db, proposal)
        out.append(
            WaitingStore(
                proposal=proposal,
                receipts=[
                    WaitingReceipt(
                        document_id=document.id,
                        purchase_id=None if purchase is None else purchase.id,
                        at=(purchase.purchased_at if purchase is not None else None)
                        or document.captured_at
                        or document.created_at,
                    )
                    for document, _, purchase in held
                ],
                vendor=None if known.vendor_id is None else await db.get(Vendor, known.vendor_id),
                location=(
                    None
                    if known.location_id is None
                    else await db.get(VendorLocation, known.location_id)
                ),
            )
        )
    return out


async def count_waiting(db: AsyncSession) -> tuple[int, datetime | None]:
    row = await db.execute(
        select(func.count(), func.min(StoreProposal.created_at)).where(
            StoreProposal.status == "ready", _needed()
        )
    )
    count, oldest = row.one()
    return int(count), oldest


async def _open(db: AsyncSession, proposal_id: uuid.UUID) -> StoreProposal:
    proposal = (
        await db.execute(
            select(StoreProposal)
            .where(StoreProposal.id == proposal_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if proposal is None:
        raise ApiError(404, "not_found", "No such new store.")
    if proposal.status not in PROPOSAL_OPEN:
        raise ApiError(409, "already_decided", "This store was already decided.")
    return proposal


async def _vendor(db: AsyncSession, data: dict[str, Any]) -> Vendor:
    """The vendor named, or a new one; never a second one of the same name."""
    if data.get("vendor_id") is not None:
        vendor = await geo.get_vendor(db, data["vendor_id"])
    else:
        existing = await geo.find_vendor_by_name(db, data["vendor_name"])
        if existing is None:
            return await geo.create_vendor_row(
                db, name=data["vendor_name"], kind=data["kind"], website=data.get("website")
            )
        vendor = existing
    if not vendor.active:
        raise ApiError(
            409, "vendor_inactive", f"{vendor.name} is deactivated. Activate it on its page first."
        )
    return vendor


async def accept(
    db: AsyncSession, user: AppUser, proposal_id: uuid.UUID, data: dict[str, Any]
) -> VendorLocation:
    """Add the store as the person left the form, and give it to its receipts, all at
    once or not at all."""
    proposal = await _open(db, proposal_id)
    vendor = await _vendor(db, data)
    number = (data.get("store_number") or "").strip()
    location = await geo.create_location_row(
        db,
        {
            "name": data["location_name"],
            "lat": data["lat"],
            "lon": data["lon"],
            "address": data.get("address"),
            "phone": data.get("phone"),
            "opening_hours": data.get("opening_hours"),
            "receipt_identifiers": [number] if number else [],
        },
        vendor=vendor,
    )
    await close_as(db, proposal, "accepted", location.id, user.id)
    await db.commit()
    return await geo.get_location(db, location.id)


async def match(
    db: AsyncSession, user: AppUser, proposal_id: uuid.UUID, location_id: uuid.UUID
) -> VendorLocation:
    proposal = await _open(db, proposal_id)
    if not await capture.is_active_store(db, location_id):
        raise ApiError(404, "not_found", "No such store, or it is no longer active.")
    await close_as(db, proposal, "matched", location_id, user.id)
    await db.commit()
    return await geo.get_location(db, location_id)


async def dismiss(db: AsyncSession, user: AppUser, proposal_id: uuid.UUID) -> None:
    proposal = await _open(db, proposal_id)
    await close_as(db, proposal, "dismissed", None, user.id)
    await db.commit()


async def settle_once(db: AsyncSession) -> bool:
    """Close one proposal that no receipt needs any more, and give a decided store to
    drafts written since. Matched when its receipts were all given one store."""
    given = await give_store(db)
    await db.commit()
    proposal = (
        await db.execute(
            select(StoreProposal)
            .where(StoreProposal.status.in_(PROPOSAL_OPEN), ~_needed())
            .order_by(StoreProposal.created_at, StoreProposal.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
    ).scalar_one_or_none()
    if proposal is None:
        await db.rollback()
        return given > 0
    held = await db.execute(_receipts(ReceiptDocument.store_proposal_id == proposal.id, _kept))
    stores = {
        purchase.vendor_location_id
        for _, _, purchase in held
        if purchase is not None and purchase.status != "voided"
    }
    only = stores.pop() if len(stores) == 1 else None
    await close_as(db, proposal, "dismissed" if only is None else "matched", only, None)
    await db.commit()
    return True
