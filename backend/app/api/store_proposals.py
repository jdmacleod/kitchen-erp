"""New stores a phone reported, for a person to decide (docs/spec/19, 6D)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.models.geo import VendorLocation
from app.schemas.store_proposals import (
    KnownLocation,
    ProposalReceipt,
    ProposedPin,
    ProposedValue,
    StoreProposalAccept,
    StoreProposalDecided,
    StoreProposalList,
    StoreProposalMatch,
    StoreProposalOut,
    StoreRef,
)
from app.services import store_decisions

router = APIRouter(prefix="/store-proposals", tags=["store-proposals"])


def _out(found: store_decisions.WaitingStore) -> StoreProposalOut:
    proposal = found.proposal
    fields = dict(proposal.proposed)
    pin = fields.pop("pin", None)
    if pin is not None:
        where = ProposedPin(**pin["value"], source=pin["source"])
    elif proposal.lat is not None and proposal.lon is not None:
        where = ProposedPin(lat=proposal.lat, lon=proposal.lon, source="phone")
    else:
        where = None
    return StoreProposalOut(
        id=proposal.id,
        created_at=proposal.created_at,
        fields={name: ProposedValue(**given) for name, given in fields.items()},
        pin=where,
        vendor=None
        if found.vendor is None
        else StoreRef(id=found.vendor.id, name=found.vendor.name),
        location=None
        if found.location is None
        else KnownLocation(
            id=found.location.id,
            vendor_name=found.location.vendor.name,
            location_name=found.location.name,
        ),
        receipts=[
            ProposalReceipt(document_id=r.document_id, purchase_id=r.purchase_id, at=r.at)
            for r in found.receipts
        ],
    )


def _decided(location: VendorLocation) -> StoreProposalDecided:
    return StoreProposalDecided(
        vendor_id=location.vendor_id,
        vendor_name=location.vendor.name,
        location_id=location.id,
        location_name=location.name,
    )


@router.get("", response_model=StoreProposalList)
async def list_store_proposals(_: CurrentUser, db: DbSession) -> StoreProposalList:
    """New stores ready to decide, oldest first."""
    return StoreProposalList(items=[_out(p) for p in await store_decisions.waiting(db)])


@router.post("/{proposal_id}/accept", response_model=StoreProposalDecided)
async def accept_store_proposal(
    proposal_id: uuid.UUID, payload: StoreProposalAccept, user: CurrentUser, db: DbSession
) -> StoreProposalDecided:
    """Add the store, and its vendor when that is new, and give it to its receipts."""
    data = payload.model_dump()
    return _decided(await store_decisions.accept(db, user, proposal_id, data))


@router.post("/{proposal_id}/match", response_model=StoreProposalDecided)
async def match_store_proposal(
    proposal_id: uuid.UUID, payload: StoreProposalMatch, user: CurrentUser, db: DbSession
) -> StoreProposalDecided:
    """It is a store the household has: its receipts go there, and nothing is added."""
    location = await store_decisions.match(db, user, proposal_id, payload.vendor_location_id)
    return _decided(location)


@router.post("/{proposal_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_store_proposal(proposal_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Not a store: its receipts stay, with no store."""
    await store_decisions.dismiss(db, user, proposal_id)
