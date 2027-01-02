"""What the phone carries away from home (docs/spec/21, 6E).

Read only. Each part is one answer in an order that never varies, so that its ETag
changes only when something in it does.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.catalog import categories
from app.models import Ingredient, IngredientAlias, Recipe, RecipeIngredient
from app.schemas.phone import PhoneIngredient, PhoneRecipe, PhoneRecipeLine
from app.services.recipe_facets import tags_of
from app.services.recipe_reads import linked_body

# An ingredient is assumed to be a staple when at least one recipe in this many uses it,
# at least this many do, and it keeps for months. What is bought fresh never is, however
# long it keeps: onions are in a great many recipes, and on a great many lists.
STAPLE_ONE_IN = 12
STAPLE_AT_LEAST = 5
KEEPS_FOR_MONTHS = ("shelf_stable", "shelf_months")
BOUGHT_FRESH = ("produce", "meat", "seafood", "dairy")

# A web address in a source's words, as the recipe page finds them.
ADDRESS = re.compile(r"https?://\S+")

TIME_KEYS = ("time", "total time", "time required", "duration")


def _words(value: object) -> str | None:
    """A front matter value as text: a mapping as "prep: 10 min, cook: 25 min"."""
    if isinstance(value, Mapping):
        # Stored without its order, so what comes first in a kitchen is put first.
        ordered = sorted(value.items(), key=lambda kv: ("prep" not in kv[0], kv[0]))
        parts = [f"{k}: {said}" for k, v in ordered if (said := _words(v))]
        return ", ".join(parts) or None
    if isinstance(value, list):
        return ", ".join(said for v in value if (said := _words(v))) or None
    text = " ".join(str(value).split()) if value is not None else ""
    return text or None


def _web_address(text: str | None) -> bool:
    if text is None:
        return False
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def _bare(address: str) -> str:
    """An address without the punctuation of the words around it. A closing bracket stays
    when the address opened it: ``https://recipes.example/dish_(classic)``."""
    while address and (
        address[-1] in ".,;:!?"
        or any(
            address[-1] == end and address.count(end) > address.count(start)
            for start, end in ("()", "[]")
        )
    ):
        address = address[:-1]
    return address


def credit(front_matter: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Who a recipe came from and its web page, from ``source`` (text, or a mapping of
    name, author and url), ``author`` and the dotted spellings of the same."""
    source = front_matter.get("source")
    held = source if isinstance(source, Mapping) else {"name": source}

    def first(*keys: str) -> str | None:
        for key in keys:
            if said := _words(held.get(key)) or _words(front_matter.get(f"source.{key}")):
                return said
        return None

    name, url = first("name"), first("url")
    author = first("author") or _words(front_matter.get("author"))
    if name and (found := ADDRESS.search(name)):
        # "A. Cook, https://…": the words and the address apart.
        url = url or _bare(found[0])
        name = name.replace(found[0], "").strip(" ,;:()[]–-") or None
    who = ", ".join(dict.fromkeys(said for said in (name, author) if said)) or None
    return who, url if _web_address(url) else None


def _time(front_matter: Mapping[str, Any]) -> str | None:
    return next((said for k in TIME_KEYS if (said := _words(front_matter.get(k)))), None)


def _phone_recipe(row: Recipe) -> PhoneRecipe:
    meta = row.front_matter or {}
    source, source_url = credit(meta)
    body = linked_body(row.body, {line.seq: line.ref_recipe_id for line in row.ingredients})
    return PhoneRecipe.model_validate(
        {
            "id": row.id,
            "title": row.title,
            "path": row.path,
            "tags": tags_of(meta.get("tags")),
            "servings": row.servings,
            "servings_text": row.servings_text,
            "makes": row.makes_text,
            "time": _time(meta),
            "source": source,
            "source_url": source_url,
            "lines": [PhoneRecipeLine.model_validate(line) for line in row.ingredients],
            # How a line could be written better is for whoever edits the file.
            "body": body and [_without_hints(section) for section in body],
        }
    )


def _without_hints(section: dict[str, Any]) -> dict[str, Any]:
    steps = [
        [{k: v for k, v in item.items() if k != "hints"} for item in step]
        for step in section.get("steps", [])
    ]
    return {**section, "steps": steps}


async def recipes(db: AsyncSession) -> list[PhoneRecipe]:
    """Every recipe whose file is there and reads without an error."""
    rows = await db.execute(
        select(Recipe)
        .where(Recipe.status == "ok")
        .options(selectinload(Recipe.ingredients))
        .order_by(Recipe.path)
    )
    return [_phone_recipe(row) for row in rows.scalars()]


def assumed_staple(row: Ingredient, uses: int, recipe_count: int) -> bool:
    """Whether a household probably always has it, from how its recipes use it."""
    return (
        uses >= STAPLE_AT_LEAST
        and uses * STAPLE_ONE_IN >= recipe_count
        and row.perishability in KEEPS_FOR_MONTHS
        and categories.key(row.category) not in BOUGHT_FRESH
    )


async def ingredients(db: AsyncSession) -> list[PhoneIngredient]:
    """Every active ingredient, and any other that a recipe here still names."""
    counted = await db.execute(
        select(RecipeIngredient.ingredient_id, func.count(RecipeIngredient.recipe_id.distinct()))
        .join(Recipe, Recipe.id == RecipeIngredient.recipe_id)
        .where(Recipe.status == "ok", RecipeIngredient.ingredient_id.is_not(None))
        .group_by(RecipeIngredient.ingredient_id)
    )
    uses: dict[uuid.UUID, int] = dict(counted.tuples().all())
    recipe_count = await db.scalar(select(func.count(Recipe.id)).where(Recipe.status == "ok"))
    spellings: dict[uuid.UUID, list[str]] = defaultdict(list)
    for ingredient_id, name in await db.execute(
        select(IngredientAlias.ingredient_id, IngredientAlias.name_norm).order_by(
            IngredientAlias.name_norm
        )
    ):
        spellings[ingredient_id].append(name)
    rows = await db.execute(
        select(Ingredient)
        .where(or_(Ingredient.active.is_(True), Ingredient.id.in_(uses)))
        .order_by(Ingredient.name, Ingredient.id)
    )
    return [
        PhoneIngredient(
            id=row.id,
            name=row.name,
            spellings=spellings[row.id],
            category_key=categories.key(row.category),
            parent_id=row.parent_id,
            staple="assumed"
            if assumed_staple(row, uses.get(row.id, 0), recipe_count or 0)
            else None,
        )
        for row in rows.scalars()
    ]
