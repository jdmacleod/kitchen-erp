"""The copy the phone carries (docs/spec/21, 6E). Nothing here says what anything cost,
where it was bought or which kitchen it is for."""

from __future__ import annotations

import uuid
from typing import Literal

from app.catalog.categories import CategoryKey
from app.schemas.base import ApiModel, DecimalStr
from app.schemas.recipes import BodySection, QtyKind, Resolution


class PhoneRecipeLine(ApiModel):
    """One ingredient line as written, and what it was matched to."""

    seq: int
    section: str | None
    raw_name: str
    qty_kind: QtyKind
    qty: DecimalStr | None
    qty_high: DecimalStr | None
    qty_text: str | None
    unit_text: str | None
    note: str | None
    negligible: bool
    resolution: Resolution
    ingredient_id: uuid.UUID | None
    # Another recipe used here: its path as written, and its id when there is one.
    ref_path: str | None
    ref_recipe_id: uuid.UUID | None


class PhoneRecipe(ApiModel):
    id: uuid.UUID
    title: str
    # Relative to the collection: its folders, and whether it is under `private/`.
    path: str
    tags: list[str]
    servings: DecimalStr | None
    servings_text: str | None
    makes: str | None
    # As the file says it: "35 minutes", or "prep: 10 min, cook: 25 min".
    time: str | None
    # Who it came from, and the page it came from when the file gives one.
    source: str | None
    source_url: str | None
    lines: list[PhoneRecipeLine]
    # The steps; null for a recipe last read before they were kept.
    body: list[BodySection] | None


class PhoneRecipeList(ApiModel):
    items: list[PhoneRecipe]


class PhoneIngredient(ApiModel):
    id: uuid.UUID
    name: str
    spellings: list[str]
    category_key: CategoryKey | None
    # The ingredient it is a kind of: salmon's is fish.
    parent_id: uuid.UUID | None
    # "assumed": many recipes use it and it keeps for months, so it is probably there.
    staple: Literal["assumed"] | None


class PhoneIngredientList(ApiModel):
    items: list[PhoneIngredient]
