"""What is probably at home, and what a person says about it (21, 5A)."""

from __future__ import annotations

import uuid
from typing import Literal

from app.catalog.at_home import State
from app.catalog.categories import CategoryKey
from app.schemas.base import ApiModel


class AtHomeItem(ApiModel):
    ingredient_id: uuid.UUID
    name: str
    category_key: CategoryKey | None
    state: State
    # Why, in words a person can check. A guess is never shown without it.
    reason: str
    out: bool  # a person said it is out, and it hasn't been bought since
    staple: bool


class AtHomeOut(ApiModel):
    home_base_id: uuid.UUID
    items: list[AtHomeItem]
    # Whether anything was ever bought for this kitchen: without that there is no guess.
    has_purchases: bool
    # What the guess can't see: receipts still in review, and committed purchases from
    # a store that is set to no kitchen.
    receipts_in_review: int
    purchases_without_kitchen: int


class MarkIn(ApiModel):
    home_base_id: uuid.UUID
    ingredient_id: uuid.UUID
    said: Literal["have", "out"]


class MarkOut(ApiModel):
    id: uuid.UUID  # to take it back
    item: AtHomeItem


class StapleIn(ApiModel):
    # null goes back to what the server assumes from the recipes.
    staple: bool | None


class StapleOut(ApiModel):
    ingredient_id: uuid.UUID
    staple: bool
    source: Literal["said", "assumed"]
