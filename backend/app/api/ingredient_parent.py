"""What an ingredient is a kind of (07, 3D; #525)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.catalog import IngredientOut
from app.schemas.ingredient_parent import ParentIn
from app.services import catalog, ingredient_made_by, ingredient_parent

router = APIRouter(tags=["catalog"])


@router.put("/ingredients/{ingredient_id}/parent", response_model=IngredientOut)
async def set_parent(
    ingredient_id: uuid.UUID, payload: ParentIn, _: CurrentUser, db: DbSession
) -> IngredientOut:
    """Say what this ingredient is a kind of: bourbon, of whiskey.

    Commits, then recomputes the recipes with a line of either, and of the parent it
    had (``recomputed``, ``recompute_failed``). 409 ``parent_is_kind`` or ``has_kinds``
    when that would make two levels; 422 ``parent_unit`` when their units differ.
    """
    ingredient = await catalog.get_ingredient(db, ingredient_id)
    before = await ingredient_parent.set_parent(db, ingredient, payload.parent_id)
    return await ingredient_made_by.after_link(db, ingredient, also=before)


@router.delete("/ingredients/{ingredient_id}/parent", response_model=IngredientOut)
async def clear_parent(ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession) -> IngredientOut:
    ingredient = await catalog.get_ingredient(db, ingredient_id)
    before = await ingredient_parent.clear_parent(db, ingredient)
    return await ingredient_made_by.after_link(db, ingredient, also=before)
