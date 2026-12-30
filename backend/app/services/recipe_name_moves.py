"""Moving a recipe name from one ingredient to another (07, 3C; #524, ruling J2).

A decision on the resolve page settles a waiting name. This changes one already
settled: the name's spelling goes to the chosen ingredient and every recipe line
with that name follows, as do its plurals, which resolve through it. Nothing is
merged, and products, prices and the ingredient's other spellings stay where they
are. A pin on a moved line is removed unless its product is of the new ingredient or a
kind of it, since a pin must fulfil its line.

An ingredient's own name can't move: it would still name that ingredient. A name
that is also another ingredient's own name moves only there.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.names import normalize_name, singulars
from app.core.errors import ApiError
from app.models import Ingredient, IngredientAlias, Product, Recipe, RecipeIngredient, RecipePin
from app.schemas.catalog import IngredientSummary
from app.schemas.recipe_names import NameMoveIn, NameMoveOut, NameUseOut
from app.schemas.recipes import ResolveRecipe
from app.services import (
    ingredient_parent,
    recipe_alternatives,
    recipe_cost_triggers,
    recipe_resolution,
)
from app.services.catalog import IngredientIndex, ingredient_index

_SETTLED = RecipeIngredient.resolution.in_(("alias", "manual"))


@dataclass(frozen=True)
class _Use:
    """The lines a name reaches: its own, and those of the plurals it resolves."""

    held_by: frozenset[uuid.UUID]
    names: frozenset[str]
    index: IngredientIndex

    @property
    def lines(self):
        return (_SETTLED, RecipeIngredient.name_norm.in_(self.names))

    @property
    def pins(self):
        return RecipePin.name_norm.in_(self.names)


async def _use(db: AsyncSession, name_norm: str, ingredient_id: uuid.UUID) -> _Use:
    held = frozenset(
        (
            await db.execute(
                select(RecipeIngredient.ingredient_id)
                .where(_SETTLED, RecipeIngredient.name_norm == name_norm)
                .distinct()
            )
        ).scalars()
    )
    if not held:
        raise ApiError(404, "not_found", "No recipe line with that name has an ingredient.")
    if ingredient_id not in held:
        raise ApiError(
            409, "name_moved", "That name means another ingredient now. Reload to see which."
        )
    index = await ingredient_index(db)
    # A plural moved before is ``manual`` like the name it followed. One spelled on the
    # ingredient its lines are on was settled there by itself, and stays. A spelling on
    # any other ingredient doesn't hold it: creating "Moon dust" also spells "moon dusts".
    settled = await db.execute(
        select(RecipeIngredient.name_norm)
        .where(_SETTLED, RecipeIngredient.ingredient_id.in_(held))
        .distinct()
    )
    plurals = {
        name
        for name in settled.scalars()
        if name_norm in singulars(name)
        and not any(
            i.id in held for i in index.by_norm.get(name, []) + index.by_spelling.get(name, [])
        )
    }
    return _Use(held, frozenset({name_norm} | plurals), index)


def _is_own_name(use: _Use, name_norm: str) -> bool:
    return any(i.id in use.held_by for i in use.index.by_norm.get(name_norm, []))


async def preview(db: AsyncSession, name_norm: str, ingredient_id: uuid.UUID) -> NameUseOut:
    """What a move would change; writes nothing."""
    name_norm = name_norm.strip()
    use = await _use(db, name_norm, ingredient_id)
    ingredient = await db.get(Ingredient, ingredient_id)
    lines = await db.scalar(select(func.count()).select_from(RecipeIngredient).where(*use.lines))
    recipes = await db.execute(
        select(Recipe.id, Recipe.title, Recipe.path)
        .where(Recipe.id.in_(select(RecipeIngredient.recipe_id).where(*use.lines)))
        .order_by(func.lower(Recipe.title), Recipe.path)
    )
    pins = await db.scalar(select(func.count()).select_from(RecipePin).where(use.pins))
    return NameUseOut(
        name_norm=name_norm,
        ingredient=IngredientSummary.model_validate(ingredient),
        other_names=sorted(use.names - {name_norm}),
        lines=lines or 0,
        recipes=[ResolveRecipe(id=i, title=title, path=path) for i, title, path in recipes],
        pins=pins or 0,
        own_name=_is_own_name(use, name_norm),
    )


async def _target(db: AsyncSession, payload: NameMoveIn) -> Ingredient:
    if payload.ingredient is not None:
        return await recipe_resolution.create_ingredient(db, payload.ingredient)
    assert payload.ingredient_id is not None  # the schema requires one  # noqa: S101
    return await recipe_resolution.chosen_ingredient(db, payload.ingredient_id)


async def _release(db: AsyncSession, name_norm: str, use: _Use) -> None:
    """Take the spelling off the ingredient the lines are on now, so the new one can
    have it. One that a third ingredient holds stays, and ``learn_name`` refuses."""
    await db.execute(
        delete(IngredientAlias)
        .where(
            IngredientAlias.name_norm == name_norm, IngredientAlias.ingredient_id.in_(use.held_by)
        )
        .execution_options(synchronize_session=False)
    )


async def move(db: AsyncSession, payload: NameMoveIn) -> NameMoveOut:
    """Move the name, its lines and their costs in one transaction."""
    name_norm = payload.name_norm.strip()
    use = await _use(db, name_norm, payload.from_ingredient_id)
    if _is_own_name(use, name_norm):
        raise ApiError(409, "own_name", "That is the ingredient's own name, so it can't move.")
    await _release(db, name_norm, use)
    target = await _target(db, payload)
    if use.held_by == {target.id}:
        raise ApiError(409, "same_ingredient", f"That name already means {target.name}.")
    others = [i for i in use.index.by_norm.get(name_norm, []) if i.id != target.id]
    if others:
        raise ApiError(
            409,
            "alias_taken",
            f"“{name_norm}” is the name of {others[0].name}. Move it there instead.",
            details={"holder": others[0].name, "holder_id": str(others[0].id)},
        )
    if normalize_name(target.name) != name_norm:
        await recipe_resolution.learn_name(db, target, name_norm)
    pending = await recipe_cost_triggers.unmatched_lines(db)
    moved = await db.execute(
        update(RecipeIngredient)
        .where(*use.lines)
        .values(ingredient_id=target.id, resolution="manual")
        .returning(RecipeIngredient.recipe_id)
        .execution_options(synchronize_session=False)
    )
    recipe_ids = list(moved.scalars())
    unpinned = await db.execute(
        delete(RecipePin)
        .where(
            use.pins,
            RecipePin.product_id.in_(
                select(Product.id).where(
                    Product.ingredient_id.not_in(ingredient_parent.fulfils(target.id))
                )
            ),
        )
        .returning(RecipePin.id)
        .execution_options(synchronize_session=False)
    )
    unpinned_ids = list(unpinned.scalars())
    await db.flush()
    await recipe_resolution.resolve_unmatched(db)
    # The moved lines' recipes, any a waiting line of which this settled, and those
    # that may name it as an alternative in a note (#434).
    touched = set(recipe_ids) | await recipe_cost_triggers.settled_recipes(db, pending)
    touched |= set(await recipe_alternatives.recipes_with_any(db))
    await recipe_cost_triggers.after_recipes_changed(db, touched)
    await db.commit()
    await db.refresh(target)
    return NameMoveOut(
        name_norm=name_norm,
        ingredient=IngredientSummary.model_validate(target),
        lines=len(recipe_ids),
        recipes=len(set(recipe_ids)),
        unpinned=len(unpinned_ids),
    )
