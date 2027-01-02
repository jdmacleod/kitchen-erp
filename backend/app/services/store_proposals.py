"""New stores reported from a phone (docs/spec/19, 6D): a proposal, never a store."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import new_id
from app.models import (
    AppUser,
    IngestJob,
    IngestStageResult,
    Purchase,
    ReceiptDocument,
    StoreProposal,
)
from app.models.store_proposals import PROPOSAL_DECIDED, PROPOSAL_OPEN
from app.services import capture

NAME_MAX = 200


@dataclass(frozen=True)
class NewStore:
    """The store a phone says its receipt came from, by the id the phone made."""

    client_id: uuid.UUID
    name: str | None = None
    accuracy_m: Decimal | None = None


def clean_name(value: str | None) -> str | None:
    """One line of printable text, or None. A name never costs anyone a receipt, so
    an odd one is tidied here, not refused."""
    text = "".join(c if c.isprintable() else " " for c in value or "")
    return " ".join(text.split())[:NAME_MAX].strip() or None


async def receive(
    db: AsyncSession, *, user: AppUser, new: NewStore, lat: Decimal | None, lon: Decimal | None
) -> StoreProposal:
    """The proposal for this store, made once per phone id and locked until commit.

    A later receipt fills in what the first one lacked. A decided proposal is left
    as it is, so a late receipt never reopens it or brings the position back.
    """
    await db.execute(
        insert(StoreProposal)
        .values(id=new_id(), user_id=user.id, client_id=new.client_id, status="waiting")
        .on_conflict_do_nothing(constraint="uq_store_proposal_client")
    )
    proposal = (
        await db.execute(
            select(StoreProposal)
            .where(StoreProposal.user_id == user.id, StoreProposal.client_id == new.client_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if proposal.status in PROPOSAL_OPEN:
        proposal.name = proposal.name or clean_name(new.name)
        if proposal.lat is None and lat is not None:
            proposal.lat, proposal.lon, proposal.accuracy_m = lat, lon, new.accuracy_m
    return proposal


async def reported_as(db: AsyncSession, document: ReceiptDocument, client_id: uuid.UUID) -> bool:
    """Whether this receipt belongs to the store the phone calls ``client_id``."""
    if document.store_proposal_id is None:
        return False
    proposal = await db.get(StoreProposal, document.store_proposal_id)
    return proposal is not None and proposal.client_id == client_id


async def decided(db: AsyncSession, user: AppUser) -> list[StoreProposal]:
    """What became of the stores this user's phones reported, in a steady order."""
    found = await db.execute(
        select(StoreProposal)
        .where(StoreProposal.user_id == user.id, StoreProposal.status.in_(PROPOSAL_DECIDED))
        .order_by(StoreProposal.decided_at, StoreProposal.id)
    )
    return list(found.scalars())


async def decided_store(db: AsyncSession, proposal: StoreProposal) -> uuid.UUID | None:
    """The store a late receipt belongs to, when the proposal already ended in one
    that is still open for business."""
    found = proposal.vendor_location_id
    if proposal.status in PROPOSAL_OPEN or found is None:
        return None
    return found if await capture.is_active_store(db, found) else None


async def close_as(
    db: AsyncSession,
    proposal: StoreProposal,
    status: str,
    location_id: uuid.UUID | None,
    decided_by: uuid.UUID | None,
) -> None:
    """End an open proposal, erase where it was seen, and point its receipts at the
    store. Needs the proposal's row lock; the caller commits."""
    proposal.status = status
    proposal.vendor_location_id = location_id
    proposal.decided_by = decided_by
    proposal.decided_at = datetime.now(UTC)
    proposal.lat = proposal.lon = proposal.accuracy_m = None
    proposal.proposed = {k: v for k, v in proposal.proposed.items() if k != "pin"}
    await db.flush()
    await db.execute(
        update(ReceiptDocument)
        .where(ReceiptDocument.store_proposal_id == proposal.id)
        .values(
            capture_location_id=location_id,
            capture_location_source=None if location_id is None else "person",
        )
    )
    await give_store(db)


async def give_store(db: AsyncSession) -> int:
    """Set the store on drafts that have none, from a proposal that ended in one.

    For receipts read before the decision, whose match could not know of it: those
    drafted by then, and one whose lines were still being read. A receipt read since
    has weighed it already. The caller commits.
    """
    read_since = (
        select(IngestStageResult.id)
        .where(
            IngestStageResult.job_id == IngestJob.id,
            IngestStageResult.stage == "header",
            IngestStageResult.created_at > StoreProposal.decided_at,
        )
        .exists()
    )
    given = await db.execute(
        update(Purchase)
        .where(
            Purchase.status == "draft",
            Purchase.vendor_location_id.is_(None),
            IngestJob.purchase_id == Purchase.id,
            IngestJob.receipt_document_id == ReceiptDocument.id,
            ReceiptDocument.store_proposal_id == StoreProposal.id,
            StoreProposal.status.in_(("accepted", "matched")),
            StoreProposal.vendor_location_id.is_not(None),
            ~read_since,
        )
        .values(vendor_location_id=StoreProposal.vendor_location_id, updated_at=func.now())
        .returning(Purchase.id)
        .execution_options(synchronize_session="fetch")
    )
    return len(given.all())
