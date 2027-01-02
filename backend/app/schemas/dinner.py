"""Dinner this week (22, 5B): what can be made, what was picked, and what is missing."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from app.recipes.dinner import Standing
from app.schemas.base import ApiModel
from app.schemas.recipe_facets import RecipeTagCount
from app.schemas.recipes import RecipeCostSummary


class DinnerIngredient(ApiModel):
    ingredient_id: uuid.UUID
    name: str
    # `have` is a guess unless a person said so; `check` is worth a look before buying;
    # `missing` was marked out, or nothing says it was ever here.
    standing: Standing
    reason: str


class PickIngredient(DinnerIngredient):
    # On the kitchen's open list, ticked or not; null when it isn't on it.
    on_list: Literal["to_buy", "ticked"] | None


class DinnerRecipe(ApiModel):
    id: uuid.UUID
    title: str
    time: str | None
    tags: list[str]
    last_cooked: date | None
    missing: list[DinnerIngredient]
    check: list[DinnerIngredient]
    # Lines nothing can be said about: not matched, or a recipe that can't be followed.
    unknown: list[str]
    cost: RecipeCostSummary | None


class DinnerPickOut(ApiModel):
    id: uuid.UUID
    recipe_id: uuid.UUID
    title: str
    time: str | None
    picked_at: datetime
    last_cooked: date | None
    ingredients: list[PickIngredient]
    unknown: list[str]


class DinnerGroups(ApiModel):
    ready: list[DinnerRecipe]
    check: list[DinnerRecipe]
    one: list[DinnerRecipe]
    two: list[DinnerRecipe]


class DinnerFolder(ApiModel):
    path: str
    chosen: bool


class DinnerOut(ApiModel):
    home_base_id: uuid.UUID
    has_purchases: bool
    picks: list[DinnerPickOut]
    groups: DinnerGroups
    # Recipes that need more than two things; the nearest are named only when someone
    # starts from ingredients they picked.
    more_count: int
    more: list[DinnerRecipe]
    # Recipes a time filter can't place, because they give no time it can read.
    no_time: int
    folders: list[DinnerFolder]
    tags: list[RecipeTagCount]


class PickIn(ApiModel):
    home_base_id: uuid.UUID
    recipe_id: uuid.UUID


class PickAddIn(ApiModel):
    ingredient_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]


class CookedOut(ApiModel):
    id: uuid.UUID
    recipe_id: uuid.UUID
    cooked_on: date
