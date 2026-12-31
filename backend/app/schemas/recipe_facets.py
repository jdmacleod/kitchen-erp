"""What the recipes list can be narrowed by: the tags and folders in use (issue 469)."""

from __future__ import annotations

from enum import StrEnum

from app.schemas.base import ApiModel


class GroupBy(StrEnum):
    """What `kerp recipes cost-report` gives a row to (issue 610)."""

    folder = "folder"
    tag = "tag"
    recipe = "recipe"


class RecipeTagCount(ApiModel):
    tag: str
    count: int


class RecipeFolderCount(ApiModel):
    """A folder relative to the repository root; ``count`` includes its sub-folders."""

    path: str
    count: int


class RecipeFacets(ApiModel):
    """Tags most used first, then by name; folders by path."""

    tags: list[RecipeTagCount]
    folders: list[RecipeFolderCount]
