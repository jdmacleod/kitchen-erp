"""Price changes since last time (20, 2Y-1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.price_changes import (
    LastWeek,
    ListedGroup,
    PriceChangesOut,
    PriceChangeTrend,
    RepeatPurchaseList,
    StoreFilter,
)
from app.services import price_changes

router = APIRouter(prefix="/price-changes", tags=["price-changes"])


@router.get("", response_model=PriceChangesOut)
async def get_price_changes(_: CurrentUser, db: DbSession) -> PriceChangesOut:
    """What was bought again in the last 12 months, against the time before."""
    return await price_changes.summary(db)


@router.get("/trend", response_model=PriceChangeTrend)
async def get_price_change_trend(_: CurrentUser, db: DbSession) -> PriceChangeTrend:
    """How many repeat purchases cost more, the same and less, for the last eight quarters."""
    return await price_changes.trend(db)


@router.get("/last-week", response_model=LastWeek)
async def get_last_week(_: CurrentUser, db: DbSession) -> LastWeek:
    """The biggest rise last week on something bought often, for Home's weekly summary."""
    return await price_changes.last_week(db)


@router.get("/items", response_model=RepeatPurchaseList)
async def list_price_changes(
    _: CurrentUser,
    db: DbSession,
    group: ListedGroup | None = None,
    store: StoreFilter | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> RepeatPurchaseList:
    """The repeat purchases behind any of those numbers, newest first."""
    return await price_changes.items(db, group=group, store=store, limit=limit, cursor=cursor)
