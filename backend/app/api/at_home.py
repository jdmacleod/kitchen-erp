"""What is probably at home (21, 5A). Kitchen-scoped routes name their kitchen (09)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, DbSession, Idempotency
from app.schemas.at_home import AtHomeOut, MarkIn, MarkOut, StapleIn, StapleOut
from app.services import at_home

router = APIRouter(prefix="/at-home", tags=["at home"])

HomeBaseId = Annotated[uuid.UUID, Query(description="the kitchen; never inferred")]


@router.get("", response_model=AtHomeOut)
async def get_at_home(_: CurrentUser, db: DbSession, home_base_id: HomeBaseId) -> AtHomeOut:
    """The guess for each ingredient, with its reason. One with no word to say is left out."""
    return await at_home.at_home(db, home_base_id)


@router.post("/marks", response_model=MarkOut, status_code=status.HTTP_201_CREATED)
async def add_mark(
    payload: MarkIn, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    """Say an ingredient is there, or is out. *Out* holds until it is next bought."""
    if guard.replay is not None:
        return guard.replay
    out = await at_home.mark(db, user, payload)
    return await guard.commit(201, out.model_dump(mode="json"))


@router.delete("/marks/{mark_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_mark(mark_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Response:
    """Undo one tap."""
    await at_home.unmark(db, mark_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/staples/{ingredient_id}", response_model=StapleOut)
async def put_staple(
    ingredient_id: uuid.UUID, payload: StapleIn, _: CurrentUser, db: DbSession
) -> StapleOut:
    """Say an ingredient is always kept, or isn't; null goes back to the assumption."""
    return await at_home.set_staple(db, ingredient_id, payload.staple)
