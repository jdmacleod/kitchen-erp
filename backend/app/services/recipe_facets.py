"""Narrowing the recipes list by tag and by folder (07, 3E; issue 469).

``tags`` stays whatever the file says. Only a list of tags is one: a string
(``tags: basics, drinks``) is a malformed value, so it matches no filter and
offers none, and nothing here fails on it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import PurePosixPath

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Recipe
from app.schemas.recipe_facets import RecipeFacets, RecipeFolderCount, RecipeTagCount


def tags_of(value: object) -> list[str]:
    """The distinct tags of a front matter ``tags`` value; none when it is not a list."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(t for t in value if isinstance(t, str) and t))


def folders_of(path: str) -> list[str]:
    """Every folder a recipe is in, outermost first: ``mains``, ``mains/pasta``."""
    parents = [p.as_posix() for p in PurePosixPath(path).parents]
    return [p for p in reversed(parents) if p != "."]


def has_tags(tags: Sequence[str]) -> ColumnElement[bool]:
    """Recipes carrying every one of ``tags``. A stored string never contains a list."""
    return Recipe.front_matter.contains({"tags": list(tags)})


def in_folder(folder: str) -> ColumnElement[bool]:
    """Recipes in ``folder`` or below it; ``mains`` does not match ``mains-old/``."""
    return Recipe.path.startswith(f"{folder}/", autoescape=True)


def count_facets(rows: Iterable[tuple[str, object]]) -> RecipeFacets:
    """The facets of ``(path, tags value)`` rows."""
    tags: Counter[str] = Counter()
    folders: Counter[str] = Counter()
    for path, value in rows:
        tags.update(tags_of(value))
        folders.update(folders_of(path))
    return RecipeFacets(
        tags=[
            RecipeTagCount(tag=tag, count=n)
            for tag, n in sorted(tags.items(), key=lambda i: (-i[1], i[0].lower(), i[0]))
        ],
        folders=[RecipeFolderCount(path=path, count=n) for path, n in sorted(folders.items())],
    )


async def facets(db: AsyncSession) -> RecipeFacets:
    """The tags and folders of every recipe the list shows, missing ones included."""
    rows = await db.execute(select(Recipe.path, Recipe.front_matter["tags"]))
    return count_facets((path, value) for path, value in rows)
