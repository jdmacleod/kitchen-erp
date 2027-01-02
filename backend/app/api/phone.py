"""The copy the phone carries (docs/spec/21, 6E): recipes, and the ingredients they name."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.api.deps import DbSession, scoped_user
from app.api.etag import NOT_MODIFIED, kept_answer
from app.models import AppUser
from app.schemas.phone import PhoneIngredientList, PhoneRecipeList
from app.services import phone_copy

router = APIRouter(prefix="/phone", tags=["phone"])
Reader = Annotated[AppUser, Depends(scoped_user("kitchen:read"))]


@router.get("/recipes", response_model=PhoneRecipeList, responses=NOT_MODIFIED)
async def list_recipes(request: Request, _: Reader, db: DbSession) -> Response:
    """Every recipe that reads without an error, whole, in one answer with an ETag."""
    return kept_answer(request, PhoneRecipeList(items=await phone_copy.recipes(db)))


@router.get("/ingredients", response_model=PhoneIngredientList, responses=NOT_MODIFIED)
async def list_ingredients(request: Request, _: Reader, db: DbSession) -> Response:
    """Every ingredient a person can look up, with its spellings and whether it is
    assumed to be a staple."""
    return kept_answer(request, PhoneIngredientList(items=await phone_copy.ingredients(db)))
