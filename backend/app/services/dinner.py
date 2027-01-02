"""Dinner this week (22, 5B): what a kitchen can probably make, and what was picked.

The groups come from the guess (``at_home``) and the rules in ``app.recipes.dinner``.
A pick puts on the kitchen's list only what is missing: marked out, or never bought
here. What is *maybe* or *unlikely* there is named to be checked first, since 4 in 10
*unlikely* foods were found at home when the guess was tested (21, 5A).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.catalog.at_home import STATES
from app.core.errors import ApiError
from app.models import (
    AppUser,
    DinnerPick,
    Product,
    Recipe,
    RecipeCooked,
    RecipeIngredient,
    RecipePin,
)
from app.models.base import new_id
from app.models.plan import ShoppingList, ShoppingListItem
from app.recipes import dinner as rules
from app.recipes.times import minutes
from app.schemas.dinner import (
    CookedOut,
    DinnerFolder,
    DinnerGroups,
    DinnerIngredient,
    DinnerOut,
    DinnerPickOut,
    DinnerRecipe,
    PickIn,
    PickIngredient,
)
from app.schemas.plan import SkippedLine
from app.services import recipe_cost_views, shopping_lists
from app.services.at_home import Kitchen, read_kitchen
from app.services.best_by import local_date
from app.services.phone_copy import recipe_time
from app.services.recipe_expand import list_lines
from app.services.recipe_facets import count_facets, folders_of, tags_of

# A pick leaves quietly after this long.
PICK_LASTS = timedelta(days=14)
# The folders dinner starts from, by their own name; the whole collection when a
# household's folders are called something else.
DINNER_FOLDERS = frozenset(
    (
        *("main", "mains", "dinner", "dinners", "entree", "entrees", "supper", "suppers"),
        *("soup", "soups", "stew", "stews", "curry", "curries", "pasta", "pastas", "noodles"),
    )
)
NEAREST = 20


@dataclass(frozen=True, slots=True)
class Filters:
    # None takes the folders dinner starts from; an empty one, every recipe.
    folders: tuple[str, ...] | None = None
    tags: tuple[str, ...] = ()
    max_minutes: int | None = None
    not_cooked_days: int | None = None
    using: frozenset[uuid.UUID] = frozenset()


# --- what the kitchen has -----------------------------------------------------------


@dataclass
class Pantry:
    """The kitchen's answers as a recipe asks for them: a line on cheese is met by any
    kind of cheese, and what a person says of cheese itself comes first."""

    kitchen: Kitchen
    using: frozenset[uuid.UUID] = frozenset()
    kinds: dict[uuid.UUID, list[uuid.UUID]] = field(default_factory=lambda: defaultdict(list))

    def __post_init__(self) -> None:
        for known in self.kitchen.known.values():
            parent = known.ingredient.parent_id
            if parent is not None:
                self.kinds[self.kitchen.now_is.get(parent, parent)].append(known.ingredient.id)

    def uses(self, ingredient_id: uuid.UUID) -> bool:
        return not self.using.isdisjoint((ingredient_id, *self.kinds.get(ingredient_id, ())))

    def of(self, ingredient_id: uuid.UUID) -> DinnerIngredient:
        known = self.kitchen.known[ingredient_id]
        best, reason = known.answer, known.answer.reason
        if self.uses(ingredient_id):
            best, reason = replace(best, state="probably", out=False), "You chose it"
        elif not best.out:
            for kind_id in self.kinds.get(ingredient_id, ()):
                kind = self.kitchen.known[kind_id]
                if not kind.answer.out and STATES.index(kind.answer.state) < STATES.index(
                    best.state
                ):
                    best = kind.answer
                    reason = f"{kind.ingredient.name}: {kind.answer.reason}"
        standing: rules.Standing = (
            "missing"
            if best.out or best.state == "unknown"
            else "have"
            if best.state == "probably"
            else "check"
        )
        return DinnerIngredient(
            ingredient_id=ingredient_id,
            name=known.ingredient.name,
            standing=standing,
            reason=reason,
        )


# --- the recipes --------------------------------------------------------------------

# Ingredients a recipe makes that the household has no product of to buy, nor of a kind
# of it; as `recipe_expand` decides for the list.
_MADE = """
    SELECT i.id, i.made_by_recipe_id FROM ingredient i
    WHERE i.merged_into IS NULL AND i.made_by_recipe_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM product p JOIN ingredient k ON k.id = p.ingredient_id
        WHERE p.active AND (k.id = i.id OR k.parent_id = i.id))
"""


async def _recipes(db: AsyncSession) -> dict[uuid.UUID, Recipe]:
    rows = await db.scalars(select(Recipe).options(defer(Recipe.body)).order_by(Recipe.path))
    return {r.id: r for r in rows}


async def _sources(
    db: AsyncSession, recipes: dict[uuid.UUID, Recipe], kitchen: Kitchen
) -> dict[uuid.UUID, rules.Source]:
    """Every recipe's lines in three reads, however many recipes there are."""
    made = dict((await db.execute(text(_MADE))).tuples().all())
    pins = {
        (recipe_id, name): ingredient_id
        for recipe_id, name, ingredient_id in (
            await db.execute(
                select(RecipePin.recipe_id, RecipePin.name_norm, Product.ingredient_id).join(
                    Product, Product.id == RecipePin.product_id
                )
            )
        ).tuples()
    }
    lines: dict[uuid.UUID, list[rules.Line]] = defaultdict(list)
    rows = await db.execute(
        select(
            RecipeIngredient.recipe_id,
            RecipeIngredient.raw_name,
            RecipeIngredient.name_norm,
            RecipeIngredient.resolution,
            RecipeIngredient.ingredient_id,
            RecipeIngredient.ref_recipe_id,
            RecipeIngredient.qty,
        ).order_by(RecipeIngredient.recipe_id, RecipeIngredient.seq)
    )
    for recipe_id, raw_name, name_norm, resolution, ingredient_id, ref_id, qty in rows.tuples():
        pinned = pins.get((recipe_id, name_norm))
        found = ingredient_id or pinned
        found = kitchen.now_is.get(found, found) if found is not None else None
        lines[recipe_id].append(
            rules.Line(
                raw_name=raw_name,
                resolution=resolution,
                ingredient_id=found if found in kitchen.known else None,
                ref_recipe_id=ref_id,
                made_by=made.get(found) if found is not None and pinned is None else None,
                has_qty=bool(qty),
            )
        )
    return {
        r.id: rules.Source(
            lines=lines[r.id],
            readable=r.status == "ok",
            has_yield=r.makes_qty is not None and r.makes_unit is not None,
        )
        for r in recipes.values()
    }


def _meta(recipe: Recipe) -> dict:
    return recipe.front_matter or {}


def _folders(recipes: Collection[Recipe], chosen: tuple[str, ...] | None) -> list[DinnerFolder]:
    every = sorted({path for r in recipes for path in folders_of(r.path)})
    if chosen is None:
        chosen = tuple(p for p in every if p.rsplit("/", 1)[-1].lower() in DINNER_FOLDERS)
    return [DinnerFolder(path=p, chosen=p in chosen) for p in every]


async def _last_cooked(db: AsyncSession, home_base_id: uuid.UUID) -> dict[uuid.UUID, date]:
    rows = await db.execute(
        select(RecipeCooked.recipe_id, func.max(RecipeCooked.cooked_on))
        .where(RecipeCooked.home_base_id == home_base_id)
        .group_by(RecipeCooked.recipe_id)
    )
    return dict(rows.tuples().all())


# --- the page -----------------------------------------------------------------------


async def page(db: AsyncSession, home_base_id: uuid.UUID, filters: Filters) -> DinnerOut:
    now = datetime.now(UTC)
    kitchen = await read_kitchen(db, home_base_id, now)
    pantry = Pantry(kitchen, frozenset(kitchen.now_is.get(i, i) for i in filters.using))
    recipes = await _recipes(db)
    sources = await _sources(db, recipes, kitchen)
    cooked = await _last_cooked(db, home_base_id)
    picks = await _open_picks(db, home_base_id, now)
    picked = {p.recipe_id for p in picks}
    readable = [r for r in recipes.values() if r.status == "ok"]
    folders = _folders(readable, filters.folders)
    chosen = {f.path for f in folders if f.chosen}
    if chosen:
        readable = [r for r in readable if not chosen.isdisjoint(folders_of(r.path))]
    tags = count_facets((r.path, _meta(r).get("tags")) for r in readable).tags

    wanted = {t.casefold() for t in filters.tags}
    since = (
        local_date(now) - timedelta(days=filters.not_cooked_days)
        if filters.not_cooked_days is not None
        else None
    )
    found: dict[rules.Group, list[DinnerRecipe]] = defaultdict(list)
    no_time = 0
    for recipe in readable:
        own_tags = tags_of(_meta(recipe).get("tags"))
        if recipe.id in picked or not wanted <= {t.casefold() for t in own_tags}:
            continue
        last = cooked.get(recipe.id)
        if since is not None and last is not None and last > since:
            continue
        needs = rules.needs(recipe.id, sources)
        if not needs.ingredients or (
            pantry.using and not any(pantry.uses(i) for i in needs.ingredients)
        ):
            continue
        time = recipe_time(_meta(recipe))
        if filters.max_minutes is not None:
            takes = minutes(time)
            if takes is None:
                no_time += 1
                continue
            if takes > filters.max_minutes:
                continue
        asked = [pantry.of(i) for i in needs.ingredients]
        out = DinnerRecipe(
            id=recipe.id,
            title=recipe.title,
            time=time,
            tags=own_tags,
            last_cooked=last,
            missing=[i for i in asked if i.standing == "missing"],
            check=[i for i in asked if i.standing == "check"],
            unknown=list(needs.unknown),
            cost=None,
        )
        where = rules.group(len(out.missing), len(out.check) + len(out.unknown))
        found[where].append(out)
    for group in found.values():
        group.sort(
            key=lambda r: (
                len(r.missing),
                len(r.check) + len(r.unknown),
                r.title.casefold(),
                str(r.id),
            )
        )
    more = found["more"]
    nearest = more[:NEAREST] if pantry.using else []
    shown = [*found["ready"], *found["check"], *found["one"], *found["two"], *nearest]
    costs = await recipe_cost_views.summaries(db, [recipes[r.id] for r in shown])
    for row in shown:
        row.cost = costs.get(row.id)
    return DinnerOut(
        home_base_id=home_base_id,
        has_purchases=kitchen.has_purchases,
        picks=[await _pick_out(db, p, recipes[p.recipe_id], pantry, cooked) for p in picks],
        groups=DinnerGroups(
            ready=found["ready"], check=found["check"], one=found["one"], two=found["two"]
        ),
        more_count=len(more),
        more=nearest,
        no_time=no_time,
        folders=folders,
        tags=tags,
    )


# --- picks --------------------------------------------------------------------------


async def _open_picks(db: AsyncSession, home_base_id: uuid.UUID, now: datetime) -> list[DinnerPick]:
    rows = await db.scalars(
        select(DinnerPick)
        .where(
            DinnerPick.home_base_id == home_base_id,
            DinnerPick.ended_at.is_(None),
            DinnerPick.picked_at > now - PICK_LASTS,
        )
        .order_by(DinnerPick.picked_at, DinnerPick.id)
    )
    return list(rows)


async def _asked(
    db: AsyncSession, recipe_id: uuid.UUID, kitchen: Kitchen
) -> tuple[list[uuid.UUID], list[str]]:
    """What the recipe puts on a list: its ingredients, and the lines it can't add."""
    ids: dict[uuid.UUID, None] = {}
    unknown: dict[str, None] = {}
    async for line in list_lines(db, recipe_id, Decimal(1)):
        if isinstance(line, SkippedLine):
            unknown.setdefault(line.raw_name)
            continue
        found = line.line.ingredient_id
        if found is None and line.pin is not None:
            product = await db.get(Product, line.pin)
            found = product.ingredient_id if product else None
        found = kitchen.now_is.get(found, found) if found is not None else None
        if found in kitchen.known and found is not None:
            ids.setdefault(found)
        else:
            unknown.setdefault(line.line.raw_name)
    return list(ids), list(unknown)


async def _on_list(
    db: AsyncSession, home_base_id: uuid.UUID, kitchen: Kitchen
) -> dict[uuid.UUID, bool]:
    """The ingredients on the kitchen's open list, and whether one is still to buy."""
    rows = await db.execute(
        select(
            func.coalesce(ShoppingListItem.ingredient_id, Product.ingredient_id),
            ShoppingListItem.checked_at.is_(None),
        )
        .join(ShoppingList, ShoppingList.id == ShoppingListItem.list_id)
        .outerjoin(Product, Product.id == ShoppingListItem.product_id)
        .where(ShoppingList.home_base_id == home_base_id, ShoppingList.status == "open")
    )
    out: dict[uuid.UUID, bool] = {}
    for ingredient_id, to_buy in rows.tuples():
        key = kitchen.now_is.get(ingredient_id, ingredient_id)
        out[key] = out.get(key, False) or to_buy
    return out


async def _pick_out(
    db: AsyncSession,
    pick: DinnerPick,
    recipe: Recipe,
    pantry: Pantry,
    cooked: dict[uuid.UUID, date],
) -> DinnerPickOut:
    ids, unknown = await _asked(db, recipe.id, pantry.kitchen)
    on_list = await _on_list(db, pick.home_base_id, pantry.kitchen)
    # What someone chose to cook with filters the recipes; it says nothing of a pick.
    plain = Pantry(pantry.kitchen)
    return DinnerPickOut(
        id=pick.id,
        recipe_id=recipe.id,
        title=recipe.title,
        time=recipe_time(_meta(recipe)),
        picked_at=pick.picked_at,
        last_cooked=cooked.get(recipe.id),
        ingredients=[
            PickIngredient(
                **plain.of(i).model_dump(),
                on_list=None if i not in on_list else "to_buy" if on_list[i] else "ticked",
            )
            for i in ids
        ],
        unknown=unknown,
    )


async def _one_out(db: AsyncSession, pick: DinnerPick) -> DinnerPickOut:
    kitchen = await read_kitchen(db, pick.home_base_id)
    recipe = await db.get(Recipe, pick.recipe_id)
    assert recipe is not None  # noqa: S101  the pick goes with its recipe
    cooked = await _last_cooked(db, pick.home_base_id)
    return await _pick_out(db, pick, recipe, Pantry(kitchen), cooked)


async def _open_pick(
    db: AsyncSession, home_base_id: uuid.UUID, recipe_id: uuid.UUID
) -> DinnerPick | None:
    return await db.scalar(
        select(DinnerPick).where(
            DinnerPick.home_base_id == home_base_id,
            DinnerPick.recipe_id == recipe_id,
            DinnerPick.ended_at.is_(None),
        )
    )


async def pick(db: AsyncSession, user: AppUser, payload: PickIn) -> DinnerPickOut:
    """Pick a recipe and put what is missing on the list. Picking it again, or two
    people at once, is one pick and adds nothing more (5B.5)."""
    now = datetime.now(UTC)
    home_base_id = payload.home_base_id
    lst = await shopping_lists.open_list(db, home_base_id)
    recipe = await db.get(Recipe, payload.recipe_id)
    if recipe is None:
        raise ApiError(404, "not_found", "No such recipe.")
    if recipe.status != "ok":
        raise ApiError(409, "recipe_unreadable", "This recipe can't be read at the moment.")
    found = await _open_pick(db, home_base_id, recipe.id)
    if found is not None and found.picked_at > now - PICK_LASTS:
        return await _one_out(db, found)
    if found is not None:
        found.ended_at = now
        await db.flush()
    row = DinnerPick(
        home_base_id=home_base_id, recipe_id=recipe.id, picked_at=now, picked_by=user.id
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        other = await _open_pick(db, home_base_id, payload.recipe_id)
        if other is None:  # taken off again in between
            raise ApiError(409, "pick_changed", "That changed just now; try again.") from None
        return await _one_out(db, other)
    kitchen = await read_kitchen(db, home_base_id, now)
    pantry = Pantry(kitchen)
    ids, _ = await _asked(db, recipe.id, kitchen)
    await shopping_lists.add_from_recipe(
        db,
        lst,
        user,
        recipe.id,
        leave_off={i for i in ids if pantry.of(i).standing != "missing"},
        pick_id=row.id,
    )
    return await _one_out(db, row)


async def _get_pick(db: AsyncSession, pick_id: uuid.UUID) -> DinnerPick:
    row = await db.get(DinnerPick, pick_id)
    if row is None or row.ended_at is not None:
        raise ApiError(404, "not_found", "That is no longer picked.")
    return row


async def add_to_list(
    db: AsyncSession, user: AppUser, pick_id: uuid.UUID, ingredient_ids: Collection[uuid.UUID]
) -> DinnerPickOut:
    """Put ingredients of a pick on the list after all; one still to buy is left as is."""
    row = await _get_pick(db, pick_id)
    lst = await shopping_lists.open_list(db, row.home_base_id)
    kitchen = await read_kitchen(db, row.home_base_id)
    on_list = await _on_list(db, row.home_base_id, kitchen)
    wanted = {kitchen.now_is.get(i, i) for i in ingredient_ids}
    wanted = {i for i in wanted if not on_list.get(i, False)}
    if wanted:
        await shopping_lists.add_from_recipe(
            db, lst, user, row.recipe_id, only=wanted, pick_id=row.id
        )
    return await _one_out(db, row)


async def take_off(db: AsyncSession, pick_id: uuid.UUID) -> None:
    """Take a pick off, and with it the unticked items that it alone added (5B.3)."""
    row = await _get_pick(db, pick_id)
    items = await db.scalars(
        select(ShoppingListItem)
        .join(ShoppingList, ShoppingList.id == ShoppingListItem.list_id)
        .where(
            ShoppingListItem.pick_id == row.id,
            ShoppingListItem.checked_at.is_(None),
            ShoppingList.status == "open",
        )
    )
    for item in items.unique():
        await db.delete(item)
    row.ended_at = datetime.now(UTC)
    await db.commit()


# --- cooked -------------------------------------------------------------------------


async def cooked_it(db: AsyncSession, user: AppUser, payload: PickIn) -> CookedOut:
    """Record that a recipe was cooked today. Twice in a day is once (5B.6), and it says
    nothing of what was used up: one egg does not finish the box."""
    await shopping_lists.get_home_base(db, payload.home_base_id)
    if await db.get(Recipe, payload.recipe_id) is None:
        raise ApiError(404, "not_found", "No such recipe.")
    now = datetime.now(UTC)
    day = local_date(now)
    key = {"recipe_id": payload.recipe_id, "home_base_id": payload.home_base_id, "cooked_on": day}
    await db.execute(
        insert(RecipeCooked)
        .values(id=new_id(), cooked_by=user.id, **key)
        .on_conflict_do_nothing(constraint="uq_recipe_cooked_day")
    )
    row = (await db.scalars(select(RecipeCooked).filter_by(**key))).one()
    found = await _open_pick(db, payload.home_base_id, payload.recipe_id)
    if found is not None:
        found.ended_at, found.cooked_id = now, row.id
    out = CookedOut(id=row.id, recipe_id=row.recipe_id, cooked_on=row.cooked_on)
    await db.commit()
    return out


async def undo_cooked(db: AsyncSession, cooked_id: uuid.UUID) -> None:
    """Take back "Cooked it", and the pick it ended comes back."""
    row = await db.get(RecipeCooked, cooked_id)
    if row is None:
        raise ApiError(404, "not_found", "That was already taken back.")
    ended = await db.scalar(
        select(DinnerPick)
        .where(DinnerPick.cooked_id == row.id)
        .order_by(DinnerPick.picked_at.desc())
        .limit(1)
    )
    if ended is not None and await _open_pick(db, row.home_base_id, row.recipe_id) is None:
        ended.ended_at, ended.cooked_id = None, None
        await db.flush()
    await db.delete(row)
    await db.commit()
