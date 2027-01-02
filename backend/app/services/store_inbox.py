"""Needs you: new stores a phone reported, in one row (docs/spec/09 and 19, 6D)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.inbox import InboxItem
from app.services import store_decisions

ROUTE = "/catalog/vendors/new-stores"


async def new_stores(db: AsyncSession) -> list[InboxItem]:
    count, oldest = await store_decisions.count_waiting(db)
    if not count or oldest is None:
        return []
    return [
        InboxItem(
            kind="new_stores",
            title=f"{count} new {'store' if count == 1 else 'stores'} to add",
            detail="Reported from a phone. Nothing is added until you say so.",
            action_label="Review",
            action_route=ROUTE,
            created_at=oldest,
        )
    ]
