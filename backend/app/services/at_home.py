"""What is probably at home in a kitchen (21, 5A).

Worked out on each read from committed purchases, what a person said, and the staples.
Nothing is stored, so there is nothing to rebuild, and no cost or plan reads it (5A.9).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import categories, keep
from app.catalog.at_home import Answer, Bought, Said, answer
from app.core.errors import ApiError
from app.models import (
    AppUser,
    AtHomeMark,
    Ingredient,
    Product,
    Purchase,
    PurchaseLine,
    Recipe,
    RecipeIngredient,
)
from app.models.geo import HomeBase, VendorLocation
from app.schemas.at_home import AtHomeItem, AtHomeOut, MarkIn, MarkOut, StapleOut
from app.services.best_by import local_date
from app.services.phone_copy import assumed_staple


@dataclass(frozen=True)
class Known:
    ingredient: Ingredient
    answer: Answer


@dataclass(frozen=True)
class Kitchen:
    known: dict[uuid.UUID, Known]
    # An ingredient merged away, and the one that took its place.
    now_is: dict[uuid.UUID, uuid.UUID]
    has_purchases: bool


async def _require_kitchen(db: AsyncSession, home_base_id: uuid.UUID) -> None:
    if await db.get(HomeBase, home_base_id) is None:
        raise ApiError(404, "not_found", "No such kitchen.")


def _survivors(merged: dict[uuid.UUID, uuid.UUID | None]) -> dict[uuid.UUID, uuid.UUID]:
    """Every ingredient's id to the one it is today, following merges."""
    out = {}
    for start in merged:
        at, seen = start, {start}
        while (into := merged.get(at)) is not None and into not in seen:
            at = into
            seen.add(at)
        out[start] = at
    return out


async def assumed_staples(db: AsyncSession, now_is: dict[uuid.UUID, uuid.UUID]) -> set[uuid.UUID]:
    """What the server takes for a staple from how the recipes use it (6E)."""
    used: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    rows = await db.execute(
        select(RecipeIngredient.ingredient_id, RecipeIngredient.recipe_id)
        .join(Recipe, Recipe.id == RecipeIngredient.recipe_id)
        .where(Recipe.status == "ok", RecipeIngredient.ingredient_id.is_not(None))
    )
    for ingredient_id, recipe_id in rows.tuples():
        if ingredient_id is not None:
            used[now_is.get(ingredient_id, ingredient_id)].add(recipe_id)
    recipes = await db.scalar(select(func.count(Recipe.id)).where(Recipe.status == "ok")) or 0
    ingredients = await db.scalars(select(Ingredient).where(Ingredient.id.in_(used)))
    return {i.id for i in ingredients if assumed_staple(i, len(used[i.id]), recipes)}


async def _purchases(
    db: AsyncSession, home_base_id: uuid.UUID, now: datetime, now_is: dict[uuid.UUID, uuid.UUID]
) -> tuple[dict[uuid.UUID, list[Bought]], dict[uuid.UUID, datetime]]:
    """What came home to this kitchen, and when each ingredient last did."""
    bought: dict[uuid.UUID, list[Bought]] = defaultdict(list)
    last: dict[uuid.UUID, datetime] = {}
    rows = await db.execute(
        select(
            Product.ingredient_id,
            Purchase.purchased_at,
            PurchaseLine.best_by,
            PurchaseLine.stored_in,
        )
        .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
        .join(Product, Product.id == PurchaseLine.product_id)
        .join(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(
            VendorLocation.home_base_id == home_base_id,
            Purchase.status == "committed",
            Purchase.purchased_at <= now,
            PurchaseLine.removed_at.is_(None),
            PurchaseLine.line_kind == "item",
            PurchaseLine.line_total >= 0,  # a return brings nothing home
            or_(PurchaseLine.qty.is_(None), PurchaseLine.qty > 0),
        )
    )
    for ingredient_id, at, best_by, stored_in in rows.tuples():
        key = now_is.get(ingredient_id, ingredient_id)
        bought[key].append(Bought(local_date(at), best_by, stored_in == "fridge"))
        last[key] = max(at, last.get(key, at))
    return bought, last


async def _marks(
    db: AsyncSession,
    home_base_id: uuid.UUID,
    now: datetime,
    now_is: dict[uuid.UUID, uuid.UUID],
    last: dict[uuid.UUID, datetime],
) -> dict[uuid.UUID, Said]:
    """The latest thing said of each ingredient. A purchase counts from its own date, so
    a receipt reviewed late for shopping done before *out* brings nothing back (5A.4)."""
    rows = await db.scalars(
        select(AtHomeMark)
        .where(AtHomeMark.home_base_id == home_base_id, AtHomeMark.said_at <= now)
        .order_by(AtHomeMark.said_at, AtHomeMark.id)
    )
    out: dict[uuid.UUID, Said] = {}
    for mark in rows:
        key = now_is.get(mark.ingredient_id, mark.ingredient_id)
        since = key in last and mark.said_at < last[key]
        out[key] = Said(mark.said == "have", local_date(mark.said_at), since)
    return out


def _keeps(ingredient: Ingredient) -> int | None:
    place = keep.stored_in(ingredient.perishability)
    return getattr(ingredient, f"keep_{place}_days")


async def read_kitchen(
    db: AsyncSession, home_base_id: uuid.UUID, now: datetime | None = None
) -> Kitchen:
    """The answer for every ingredient in use, by its id today."""
    await _require_kitchen(db, home_base_id)
    now = now or datetime.now(UTC)
    rows = (await db.scalars(select(Ingredient))).all()
    now_is = _survivors({i.id: i.merged_into for i in rows})
    bought, last = await _purchases(db, home_base_id, now, now_is)
    said = await _marks(db, home_base_id, now, now_is, last)
    assumed = await assumed_staples(db, now_is)
    today = local_date(now)
    known = {
        i.id: Known(
            i,
            answer(
                bought.get(i.id, []),
                today,
                said=said.get(i.id),
                staple=i.id in assumed if i.staple is None else i.staple,
                keeps=_keeps(i),
            ),
        )
        for i in rows
        if i.merged_into is None
    }
    return Kitchen(known, now_is, bool(bought))


def item_out(known: Known) -> AtHomeItem:
    found, ingredient = known.answer, known.ingredient
    return AtHomeItem(
        ingredient_id=ingredient.id,
        name=ingredient.name,
        category_key=categories.key(ingredient.category),
        state=found.state,
        reason=found.reason,
        out=found.out,
        staple=found.staple,
    )


async def at_home(db: AsyncSession, home_base_id: uuid.UUID) -> AtHomeOut:
    """Everything there is a word to say about: bought here, marked, or a staple."""
    kitchen = await read_kitchen(db, home_base_id)
    shown = [k for k in kitchen.known.values() if k.ingredient.active]
    in_review = await db.scalar(
        select(func.count()).where(Purchase.status.in_(("draft", "reviewed")))
    )
    no_kitchen = await db.scalar(
        select(func.count())
        .select_from(Purchase)
        .outerjoin(VendorLocation, VendorLocation.id == Purchase.vendor_location_id)
        .where(Purchase.status == "committed", VendorLocation.home_base_id.is_(None))
    )
    return AtHomeOut(
        home_base_id=home_base_id,
        items=sorted(
            (item_out(k) for k in shown if k.answer.state != "unknown"),
            key=lambda i: (i.name.casefold(), str(i.ingredient_id)),
        ),
        has_purchases=kitchen.has_purchases,
        receipts_in_review=in_review or 0,
        purchases_without_kitchen=no_kitchen or 0,
    )


async def _ingredient(db: AsyncSession, ingredient_id: uuid.UUID) -> Ingredient:
    found = await db.get(Ingredient, ingredient_id)
    for _ in range(8):
        if found is None or found.merged_into is None:
            break
        found = await db.get(Ingredient, found.merged_into)
    if found is None:
        raise ApiError(404, "not_found", "No such ingredient.")
    return found


async def mark(db: AsyncSession, user: AppUser, payload: MarkIn) -> MarkOut:
    """Keep what a person said, from now."""
    await _require_kitchen(db, payload.home_base_id)
    ingredient_id = (await _ingredient(db, payload.ingredient_id)).id
    row = AtHomeMark(
        home_base_id=payload.home_base_id,
        ingredient_id=ingredient_id,
        said=payload.said,
        said_at=datetime.now(UTC),
        said_by=user.id,
    )
    db.add(row)
    await db.commit()
    kitchen = await read_kitchen(db, payload.home_base_id)
    return MarkOut(id=row.id, item=item_out(kitchen.known[ingredient_id]))


async def unmark(db: AsyncSession, mark_id: uuid.UUID) -> None:
    """Take back what was said: the guess is what it was before."""
    row = await db.get(AtHomeMark, mark_id)
    if row is None:
        raise ApiError(404, "not_found", "That was already taken back.")
    await db.delete(row)
    await db.commit()


async def set_staple(db: AsyncSession, ingredient_id: uuid.UUID, staple: bool | None) -> StapleOut:
    """Say an ingredient is, or is not, always kept; for every kitchen (Q2)."""
    ingredient = await _ingredient(db, ingredient_id)
    ingredient.staple = staple
    await db.commit()
    if staple is not None:
        return StapleOut(ingredient_id=ingredient.id, staple=staple, source="said")
    rows = await db.execute(select(Ingredient.id, Ingredient.merged_into))
    assumed = await assumed_staples(db, _survivors(dict(rows.tuples().all())))
    return StapleOut(ingredient_id=ingredient.id, staple=ingredient.id in assumed, source="assumed")
