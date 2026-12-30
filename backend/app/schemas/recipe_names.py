"""Moving a recipe name to another ingredient (07, 3C; #524, ruling J2)."""

from __future__ import annotations

import uuid

from pydantic import Field, model_validator

from app.schemas.catalog import ApiModel, IngredientCreate, IngredientSummary
from app.schemas.recipes import ResolveRecipe


class NameUseOut(ApiModel):
    """What moving a name would change, read before anything moves."""

    name_norm: str
    ingredient: IngredientSummary  # what it means now
    other_names: list[str]  # its plurals in recipes, which follow it
    lines: int
    recipes: list[ResolveRecipe]
    pins: int  # pinned products of those lines, which a move unpins
    own_name: bool  # it is the ingredient's own name, so it can't move


class NameMoveIn(ApiModel):
    """Exactly one of an ingredient or a new one to create. ``from_ingredient_id`` is
    what the person saw the name mean; a name that has moved since is refused."""

    name_norm: str = Field(min_length=1, max_length=500)
    from_ingredient_id: uuid.UUID
    ingredient_id: uuid.UUID | None = None
    ingredient: IngredientCreate | None = None

    @model_validator(mode="after")
    def _one_target(self) -> NameMoveIn:
        if (self.ingredient_id is None) == (self.ingredient is None):
            raise ValueError("give exactly one of ingredient_id or ingredient")
        return self


class NameMoveOut(ApiModel):
    name_norm: str
    ingredient: IngredientSummary
    lines: int
    recipes: int
    unpinned: int
