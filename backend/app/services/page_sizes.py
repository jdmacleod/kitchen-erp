"""Which size a maker's page was clipped for, when it lists several (04, 2M; #683)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import proposals as merging
from app.catalog import sizes
from app.catalog.listings import canonical_url
from app.core.errors import ApiError
from app.models import ProductCapture, ProductProposal
from app.services import maker_pages, proposals


def listed(capture: ProductCapture | None) -> list[dict[str, Any]]:
    """The sizes review asks about; none when there is nothing to ask."""
    found = maker_pages.sizes_of(capture)
    if not sizes.asks(found):
        return []
    return [
        {
            "key": s.key,
            "name": s.name,
            "pack": s.pack,
            "price": merging.price_basis(s.price),
            "bundle": s.bundle,
            "count": s.count,
            "on_page": s.here,
        }
        for s in found
    ]


async def unsized(
    db: AsyncSession, proposal: ProductProposal | None, found: list[merging.Candidate]
) -> list[merging.Candidate]:
    """A helper's answer, less what belongs to one size when the page lists several: which
    one it describes can't be told, before a size is chosen or after."""
    if proposal is None or proposal.capture_id is None:
        return found
    if not listed(await db.get(ProductCapture, proposal.capture_id)):
        return found
    return [c for c in found if c.field not in sizes.SIZED]


async def choose(
    db: AsyncSession, proposal_id: uuid.UUID, key: str, count: int | None
) -> ProductProposal:
    """Take the chosen size's details, and only its; ``other`` takes none."""
    proposal = await proposals.get_proposal(db, proposal_id)
    capture = await db.get(ProductCapture, proposal.capture_id) if proposal.capture_id else None
    found = maker_pages.sizes_of(capture)
    size = next((s for s in found if s.key == key), None)
    if capture is None or not sizes.asks(found) or (size is None and key != sizes.OTHER):
        raise ApiError(422, "unknown_size", "The page does not list that size.")
    if size is not None and size.bundle and count is None:
        raise ApiError(422, "count_needed", "Say how many are in the bundle.")
    page = canonical_url(capture.payload["page_url"], capture.payload.get("canonical_url"))[0]
    await maker_pages.one_at_a_time(db, page)
    proposal = await proposals.get_proposal(db, proposal_id, lock=True)
    proposals._pending(proposal)
    read = merging.candidates_of(proposal.fields)
    fields = merging.merge(
        maker_pages.on_makers_word(sizes.only_of(size, count, found, read, page))
    )
    match = await proposals.match_catalog(db, fields, None)
    await proposals.write_proposal(db, proposal, fields=fields, match=match, chosen_size=key)
    await maker_pages.supersede_older(db, proposal)
    await db.commit()
    return await proposals.get_proposal(db, proposal_id)
