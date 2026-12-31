"""Recipes (07, Phase 3): the indexed repository, its status, rescans and relinks
(3A); the resolve queue, decisions and pins (3C); cost snapshots (3D).

Every route takes a session or a full-access token; no API token scope reaches
recipes (07, "Data model additions"), which ``CurrentUser`` enforces.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from pydantic import StringConstraints

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import ApiError
from app.schemas.recipe_facets import RecipeFacets
from app.schemas.recipe_names import NameMoveIn, NameMoveOut, NameUseOut
from app.schemas.recipe_posted import PostedPriceUses
from app.schemas.recipes import (
    Completeness,
    CostBasis,
    CostHistoryOut,
    IngredientRecipesOut,
    RecipeCostOut,
    RecipeList,
    RecipeOut,
    RecipePinIn,
    RecipesStatus,
    RecipeStatus,
    RelinkIn,
    ResolveAskIn,
    ResolveAskOut,
    ResolveDecisionIn,
    ResolveDecisionOut,
    ResolveExactOut,
    ResolveQueueOut,
    ScanOut,
)
from app.services import (
    recipe_cost_views,
    recipe_costing,
    recipe_facets,
    recipe_name_moves,
    recipe_pages,
    recipe_posted_uses,
    recipe_resolution,
    recipe_resolution_exact,
    recipes,
    user_settings,
)

router = APIRouter(tags=["recipes"])


@router.get("/recipes", response_model=RecipeList)
async def list_recipes(
    _: CurrentUser,
    db: DbSession,
    status_: Annotated[RecipeStatus | None, Query(alias="status")] = None,
    dirty: bool | None = None,
    q: Annotated[str | None, Query(max_length=200, description="title or path")] = None,
    completeness: Completeness | None = None,
    tag: Annotated[
        list[Annotated[str, StringConstraints(min_length=1)]] | None,
        # No upper limits here or on ``folder``: /recipes/facets offers whatever the
        # files say, and a value it offers must never be refused.
        Query(description="repeatable; a recipe must carry every tag"),
    ] = None,
    folder: Annotated[
        str | None,
        Query(description="a folder of the repository, with its sub-folders"),
    ] = None,
) -> RecipeList:
    """Ordered by title; every filter runs here, not in the browser (UI-7.3)."""
    return RecipeList(
        items=await recipes.list_recipes(
            db,
            status=status_,
            dirty=dirty,
            q=q,
            completeness=completeness,
            tags=tag or (),
            folder=folder,
        )
    )


@router.get("/recipes/facets", response_model=RecipeFacets)
async def recipe_facets_in_use(_: CurrentUser, db: DbSession) -> RecipeFacets:
    """The tags and folders the indexed recipes use, for the list's filters."""
    return await recipe_facets.facets(db)


@router.get("/recipes/status", response_model=RecipesStatus)
async def recipes_status(_: CurrentUser, db: DbSession) -> RecipesStatus:
    return await recipes.status(db)


@router.post("/recipes/rescan", response_model=ScanOut)
async def rescan(_: CurrentUser, db: DbSession) -> ScanOut:
    """Run the scan inline and answer when it is done."""
    return await recipes.scan(db)


@router.get("/recipes/resolve", response_model=ResolveQueueOut)
async def resolve_queue(_: CurrentUser, db: DbSession) -> ResolveQueueOut:
    """Unmatched names grouped by normalized name, most-used first, with proposals."""
    out = await recipe_resolution.queue(db)
    out.model_configured = bool(get_settings().llm_model)
    return out


@router.post("/recipes/resolve", response_model=ResolveDecisionOut)
async def resolve_decide(
    payload: ResolveDecisionIn, user: CurrentUser, db: DbSession
) -> ResolveDecisionOut:
    """One decision for a name: an ingredient, a new one, or not an ingredient."""
    return await recipe_resolution.decide(db, user, payload)


@router.post("/recipes/resolve/exact", response_model=ResolveExactOut)
async def resolve_exact(user: CurrentUser, db: DbSession) -> ResolveExactOut:
    """Every queued name that is a standard entry's own name or listed spelling, at once."""
    resolved = await recipe_resolution_exact.accept_exact(db, user)
    remaining, _, _ = await recipe_resolution.queue_counts(db)
    return ResolveExactOut(resolved=resolved, remaining=remaining)


@router.post("/recipes/resolve/ask", response_model=ResolveAskOut)
async def resolve_ask(payload: ResolveAskIn, _: CurrentUser, db: DbSession) -> ResolveAskOut:
    """The cascade for one queued name, the local model included; suggestions only."""
    return await recipe_resolution.ask(db, payload.name_norm)


@router.get("/recipes/resolve/move", response_model=NameUseOut)
async def name_use(
    name_norm: Annotated[str, Query(min_length=1, max_length=500)],
    ingredient_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
) -> NameUseOut:
    """What moving a settled name off ``ingredient_id`` would change; writes nothing."""
    return await recipe_name_moves.preview(db, name_norm, ingredient_id)


@router.post("/recipes/resolve/move", response_model=NameMoveOut)
async def move_name(payload: NameMoveIn, _: CurrentUser, db: DbSession) -> NameMoveOut:
    """Move a settled name to another ingredient; every recipe line with it follows."""
    return await recipe_name_moves.move(db, payload)


@router.get("/recipes/posted-prices", response_model=PostedPriceUses)
async def posted_prices_in_use(_: CurrentUser, db: DbSession) -> PostedPriceUses:
    """The products whose posted price stands in for a real one, most recipes first."""
    return await recipe_posted_uses.posted_uses(db)


@router.get("/recipes/{recipe_id}", response_model=RecipeOut)
async def get_recipe(recipe_id: uuid.UUID, _: CurrentUser, db: DbSession) -> RecipeOut:
    return await recipes.recipe_out(db, await recipes.get_recipe(db, recipe_id))


@router.get("/recipes/{recipe_id}/cost", response_model=RecipeCostOut)
async def get_cost(
    recipe_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    basis: CostBasis = "latest",
    window_days: Annotated[int | None, Query(ge=1, le=3650)] = None,
    min_quality: Annotated[int | None, Query(ge=1, le=5)] = None,
    home_base_id: uuid.UUID | None = None,
) -> RecipeCostOut:
    """The recipe's cost under a basis, computed now when its current content has none.

    ``window_days`` applies to ``average`` only and defaults to the stale window.
    ``home_base_id`` asks for the per-kitchen view (17, 4A, L3): prices at that
    kitchen's locations only, computed on demand and never snapshotted, so the
    stored snapshot and the history stand; an unknown kitchen is a 422. The
    ``offers`` basis (18, X2) is that view's only: each line at the cheapest offer
    valid today at the kitchen's stores, else its latest price.
    """
    recipe = await recipes.get_recipe(db, recipe_id)
    if basis == "offers" and home_base_id is None:
        raise ApiError(422, "offers_need_kitchen", "This week's offers are a kitchen's.")
    if home_base_id is not None:
        await user_settings.require_home_base(db, home_base_id)
        view, lines, offered = await recipe_costing.compute_view(
            db, recipe, basis, window_days, min_quality, home_base_id=home_base_id
        )
        return await recipe_cost_views.cost_out(
            db, view, lines, home_base_id=home_base_id, offered=offered
        )
    snapshot = await recipe_costing.find_snapshot(db, recipe, basis, window_days, min_quality)
    if snapshot is None:
        snapshot = await recipe_costing.compute_snapshot(
            db, recipe, basis, window_days, min_quality
        )
    return await recipe_cost_views.cost_out(db, snapshot)


@router.get("/recipes/{recipe_id}/cost/history", response_model=CostHistoryOut)
async def get_cost_history(
    recipe_id: uuid.UUID, _: CurrentUser, db: DbSession, basis: CostBasis = "latest"
) -> CostHistoryOut:
    """Committed (non-provisional) snapshots under a basis, oldest first."""
    recipe = await recipes.get_recipe(db, recipe_id)
    return await recipe_cost_views.history_out(db, recipe, basis)


@router.post("/recipes/{recipe_id}/relink", response_model=RecipeOut)
async def relink(
    recipe_id: uuid.UUID, payload: RelinkIn, _: CurrentUser, db: DbSession
) -> RecipeOut:
    row = await recipes.relink(db, recipe_id, payload.target_id)
    return await recipes.recipe_out(db, row)


@router.post("/recipes/{recipe_id}/relink/dismiss", response_model=RecipeOut)
async def dismiss_relink(recipe_id: uuid.UUID, _: CurrentUser, db: DbSession) -> RecipeOut:
    """ "Not the same": the proposal goes and that candidate is never proposed again."""
    row = await recipe_pages.dismiss_relink(db, recipe_id)
    return await recipes.recipe_out(db, row)


@router.get("/ingredients/{ingredient_id}/recipes", response_model=IngredientRecipesOut)
async def ingredient_recipes(
    ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> IngredientRecipesOut:
    """Recipes whose lines resolve to the ingredient (through merges), by title (criterion 33)."""
    return await recipe_pages.recipes_using(db, ingredient_id)


@router.put("/recipes/{recipe_id}/pins/{name_norm}", response_model=RecipeOut)
async def set_pin(
    recipe_id: uuid.UUID, name_norm: str, payload: RecipePinIn, _: CurrentUser, db: DbSession
) -> RecipeOut:
    row = await recipe_resolution.set_pin(db, recipe_id, name_norm, payload.product_id)
    return await recipes.recipe_out(db, row)


@router.delete("/recipes/{recipe_id}/pins/{name_norm}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_pin(
    recipe_id: uuid.UUID, name_norm: str, _: CurrentUser, db: DbSession
) -> Response:
    await recipe_resolution.delete_pin(db, recipe_id, name_norm)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/recipes/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recipe(recipe_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Response:
    await recipes.delete_recipe(db, recipe_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
