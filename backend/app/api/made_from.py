"""What an ingredient is made from (07, 3D; #524)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.catalog import IngredientOut
from app.schemas.made_from import MadeFromIn
from app.services import catalog, ingredient_made_by, made_from

router = APIRouter(tags=["catalog"])


@router.put("/ingredients/{ingredient_id}/made-from", response_model=IngredientOut)
async def set_made_from(
    ingredient_id: uuid.UUID, payload: MadeFromIn, _: CurrentUser, db: DbSession
) -> IngredientOut:
    """What one of another ingredient gives of this one: 1 lime gives 30 ml.

    Commits, then recomputes the recipes with a line of this ingredient
    (``recomputed``, ``recompute_failed``). 422 ``made_from_unit`` when the amount
    doesn't convert to this ingredient's unit.
    """
    ingredient = await catalog.get_ingredient(db, ingredient_id)
    await made_from.set_made_from(db, ingredient, payload)
    return await ingredient_made_by.after_link(db, ingredient)


@router.delete("/ingredients/{ingredient_id}/made-from", response_model=IngredientOut)
async def clear_made_from(ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession) -> IngredientOut:
    ingredient = await catalog.get_ingredient(db, ingredient_id)
    await made_from.clear_made_from(db, ingredient)
    return await ingredient_made_by.after_link(db, ingredient)
