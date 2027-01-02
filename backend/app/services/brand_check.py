"""What accepting a proposal as a new product would do with its brand, for review to say
before it happens (03, 1H; issue 694). The rule itself is in ``new_products``."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import proposals as merging
from app.core.errors import ApiError
from app.models import Ingredient
from app.services import new_products, proposals


async def of_proposal(
    db: AsyncSession, proposal_id: uuid.UUID, asked: dict[str, Any]
) -> dict[str, Any]:
    """``dropped`` and ``kind`` for the ingredient chosen, which may not exist yet."""
    proposal = await proposals.get_proposal(db, proposal_id)
    if asked["ingredient_id"]:
        ingredient = await db.get(Ingredient, asked["ingredient_id"])
        if ingredient is None:
            raise ApiError(404, "not_found", "No such ingredient.")
    else:
        # Only its words are read, and it is never added.
        ingredient = Ingredient(
            name=asked["ingredient_name"] or "", category=asked["ingredient_category"]
        )
    try:
        fields = merging.with_person(proposal.fields, proposals.normalize_edits(asked["edits"]))
    except merging.UnknownCandidate as exc:
        raise ApiError(422, "validation_error", str(exc)) from None
    dropped, kind = await new_products.check_brand(
        db, ingredient, fields, asked["price"] or proposal.price
    )
    return {"dropped": dropped, "kind": kind}
