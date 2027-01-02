"""Dinner this week (22, 5B). Kitchen-scoped routes name their kitchen (09)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, DbSession, Idempotency
from app.schemas.dinner import CookedOut, DinnerOut, DinnerPickOut, PickAddIn, PickIn
from app.services import dinner

router = APIRouter(prefix="/dinner", tags=["dinner"])


@router.get("", response_model=DinnerOut)
async def get_dinner(
    _: CurrentUser,
    db: DbSession,
    home_base_id: Annotated[uuid.UUID, Query(description="the kitchen; never inferred")],
    folder: Annotated[
        list[str] | None,
        Query(
            max_length=50,
            description="recipe folders; none given starts from mains, soups and the like, "
            "and one empty value is every recipe",
        ),
    ] = None,
    tag: Annotated[list[str] | None, Query(max_length=20, description="all of these")] = None,
    max_minutes: Annotated[int | None, Query(ge=1, le=10000)] = None,
    not_cooked_days: Annotated[int | None, Query(ge=1, le=3650)] = None,
    using: Annotated[
        list[uuid.UUID] | None,
        Query(max_length=50, description="only recipes that use one; each counts as there"),
    ] = None,
) -> DinnerOut:
    """What was picked, and what can probably be made: now, after a look, or with one or
    two things more."""
    return await dinner.page(
        db,
        home_base_id,
        dinner.Filters(
            folders=None if folder is None else tuple(f for f in folder if f),
            tags=tuple(tag or ()),
            max_minutes=max_minutes,
            not_cooked_days=not_cooked_days,
            using=frozenset(using or ()),
        ),
    )


@router.post("/picks", response_model=DinnerPickOut, status_code=status.HTTP_201_CREATED)
async def add_pick(
    payload: PickIn, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    """Pick a recipe, and put what the kitchen is missing for it on its list."""
    if guard.replay is not None:
        return guard.replay
    out = await dinner.pick(db, user, payload)
    return await guard.commit(201, out.model_dump(mode="json"))


@router.post("/picks/{pick_id}/list", response_model=DinnerPickOut)
async def add_to_list(
    pick_id: uuid.UUID, payload: PickAddIn, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    """Put some of a pick's ingredients on the list after all, in the recipe's amounts."""
    if guard.replay is not None:
        return guard.replay
    out = await dinner.add_to_list(db, user, pick_id, payload.ingredient_ids)
    return await guard.commit(200, out.model_dump(mode="json"))


@router.delete("/picks/{pick_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_pick(pick_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Response:
    """Take a pick off, with the unticked items that it alone put on the list."""
    await dinner.take_off(db, pick_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/cooked", response_model=CookedOut, status_code=status.HTTP_201_CREATED)
async def add_cooked(
    payload: PickIn, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    """Record that a recipe was cooked here today; its pick ends."""
    if guard.replay is not None:
        return guard.replay
    out = await dinner.cooked_it(db, user, payload)
    return await guard.commit(201, out.model_dump(mode="json"))


@router.delete("/cooked/{cooked_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_cooked(cooked_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Response:
    """Undo "Cooked it"."""
    await dinner.undo_cooked(db, cooked_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
