"""The link page: standard names for existing ingredients, and merges (1G).

Registered before the catalog router, so ``/ingredients/link`` is never read
as an ingredient id.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.catalog import standard
from app.catalog.names import normalize_name
from app.schemas.catalog import DistinctIn, IngredientOut
from app.schemas.ingredient_link import (
    IngredientDuplicateList,
    IngredientDuplicatePairOut,
    IngredientDuplicateSide,
    IngredientUsdaOut,
    LinkIn,
    LinkOther,
    LinkPageOut,
    LinkRowOut,
    LinkSuggestion,
    LinkSummaryOut,
    MergeIn,
    MergeOut,
    MergeTarget,
    RenameIn,
    StandardEntryList,
    StandardEntryOut,
    UsdaDecisionIn,
    UsdaDecisionOut,
    UsdaReferenceOut,
    UsdaRelinkIn,
    UsdaReviewGroupOut,
    UsdaReviewOut,
)
from app.services import (
    catalog,
    ingredient_duplicates,
    ingredient_reconcile,
    usda_refuse,
    usda_review,
)

router = APIRouter(tags=["ingredient vocabulary"])


def _entry_out(e: standard.StandardEntry) -> StandardEntryOut:
    return StandardEntryOut(
        key=e.key, name=e.name, category=e.category, canonical_unit=e.unit, fdc_id=e.fdc
    )


def _row_out(r: ingredient_reconcile.LinkRow) -> LinkRowOut:
    suggestion = None
    if r.suggestion is not None:
        suggestion = LinkSuggestion(
            **_entry_out(r.suggestion).model_dump(exclude={"category_key"}),
            usda_description=r.usda_description,
        )
    return LinkRowOut(
        id=r.id,
        name=r.name,
        category=r.category,
        canonical_unit=r.canonical_unit,
        products=r.products,
        suggestion=suggestion,
        conflict=LinkOther(**asdict(r.conflict)) if r.conflict else None,
    )


@router.get("/standard-ingredients", response_model=StandardEntryList)
async def standard_ingredients(
    _: CurrentUser, q: str = Query("", max_length=200), limit: int = Query(10, ge=1, le=200)
) -> StandardEntryList:
    """The standard list, filtered by name or spelling; whether taken or not."""
    norm = normalize_name(q)
    entries = standard.standard_list().ingredients
    if norm:
        entries = tuple(
            e for e in entries if any(norm in normalize_name(t) for t in (e.name, *e.spellings))
        )
        entries = tuple(
            sorted(entries, key=lambda e: (not normalize_name(e.name).startswith(norm), e.name))
        )
    return StandardEntryList(items=[_entry_out(e) for e in entries[:limit]])


@router.get("/ingredients/link", response_model=LinkPageOut)
async def link_page(db: DbSession, _: CurrentUser) -> LinkPageOut:
    to_review, skipped = await ingredient_reconcile.link_rows(db)
    return LinkPageOut(
        to_review=[_row_out(r) for r in to_review], skipped=[_row_out(r) for r in skipped]
    )


@router.get("/ingredients/link/summary", response_model=LinkSummaryOut)
async def link_summary(db: DbSession, _: CurrentUser) -> LinkSummaryOut:
    return LinkSummaryOut(**await ingredient_reconcile.summary(db))


@router.post("/ingredients/merge/preview", response_model=MergeOut)
async def merge_preview(body: MergeTarget, db: DbSession, _: CurrentUser) -> MergeOut:
    """What merging would do; nothing is written."""
    done = await ingredient_reconcile.merge_preview(
        db, body.survivor_id, body.loser_id, key=body.standard_key, name=body.name
    )
    return MergeOut(**asdict(done))


@router.post("/ingredients/merge", response_model=MergeOut)
async def merge(body: MergeIn, db: DbSession, _: CurrentUser) -> MergeOut:
    done = await ingredient_reconcile.merge(
        db,
        body.survivor_id,
        body.loser_id,
        key=body.standard_key,
        name=body.name,
        copy_measures=body.copy_measures,
    )
    return MergeOut(**asdict(done))


@router.post("/ingredients/{ingredient_id}/link", response_model=IngredientOut)
async def link(
    ingredient_id: uuid.UUID, body: LinkIn, db: DbSession, _: CurrentUser
) -> IngredientOut:
    """Take a standard name. 409 merge_needed when another ingredient has it."""
    await ingredient_reconcile.link(db, ingredient_id, body.standard_key)
    return await catalog.get_ingredient(db, ingredient_id)


@router.post("/ingredients/{ingredient_id}/rename", response_model=IngredientOut)
async def rename(
    ingredient_id: uuid.UUID, body: RenameIn, db: DbSession, _: CurrentUser
) -> IngredientOut:
    """Take a typed name. 409 merge_needed when another ingredient has it."""
    await ingredient_reconcile.rename(db, ingredient_id, body.name)
    return await catalog.get_ingredient(db, ingredient_id)


@router.post("/ingredients/{ingredient_id}/skip", response_model=IngredientOut)
async def skip(ingredient_id: uuid.UUID, db: DbSession, _: CurrentUser) -> IngredientOut:
    await ingredient_reconcile.set_skipped(db, ingredient_id, True)
    return await catalog.get_ingredient(db, ingredient_id)


@router.post("/ingredients/{ingredient_id}/reopen", response_model=IngredientOut)
async def reopen(ingredient_id: uuid.UUID, db: DbSession, _: CurrentUser) -> IngredientOut:
    await ingredient_reconcile.set_skipped(db, ingredient_id, False)
    return await catalog.get_ingredient(db, ingredient_id)


# What a review group carries for the services, not for the page.
_INTERNAL = frozenset({"reconcile_state", "held"})


@router.get("/usda/review", response_model=UsdaReviewOut)
async def usda_review_list(db: DbSession, _: CurrentUser) -> UsdaReviewOut:
    """Linked ingredients with USDA densities or measures to review (03, 1G; DV2)."""
    found = await usda_review.review_list(db)
    return UsdaReviewOut(
        loaded=found.loaded,
        release_date=found.release_date,
        groups=[
            UsdaReviewGroupOut(**{k: v for k, v in asdict(g).items() if k not in _INTERNAL})
            for g in found.groups
        ],
    )


@router.post("/usda/review/{ingredient_id}", response_model=UsdaDecisionOut)
async def usda_review_decide(
    ingredient_id: uuid.UUID, body: UsdaDecisionIn, db: DbSession, _: CurrentUser
) -> UsdaDecisionOut:
    """Accept chosen suggestions as unconfirmed, or skip them. 409 density_exists on a race."""
    saved, _ingredient = await usda_review.decide(
        db,
        ingredient_id,
        density_portion_id=body.density_portion_id,
        measures=body.measures,
        skip=body.skip,
        replace_density=body.replace_density,
        mark_reviewed=body.mark_reviewed,
    )
    return UsdaDecisionOut(saved=saved, ingredient=await catalog.get_ingredient(db, ingredient_id))


@router.post("/usda/review/{ingredient_id}/link", response_model=IngredientOut)
async def usda_review_relink(
    ingredient_id: uuid.UUID, body: UsdaRelinkIn, db: DbSession, _: CurrentUser
) -> IngredientOut:
    """Link the ingredient to another USDA food, or none (#359). 422 unknown_food."""
    await usda_review.relink(db, ingredient_id, body.fdc_id)
    return await catalog.get_ingredient(db, ingredient_id)


@router.get("/ingredients/{ingredient_id}/usda", response_model=IngredientUsdaOut)
async def ingredient_usda(
    ingredient_id: uuid.UUID, db: DbSession, _: CurrentUser
) -> IngredientUsdaOut:
    """The preferred USDA food and its refuse, for the yield suggestion (07, 3D). 404 not_found."""
    await catalog.get_ingredient(db, ingredient_id)
    found = await usda_refuse.preferred_reference(db, ingredient_id)
    return IngredientUsdaOut(reference=None if found is None else UsdaReferenceOut(**asdict(found)))


@router.get("/ingredients/duplicates", response_model=IngredientDuplicateList)
async def ingredient_duplicate_pairs(db: DbSession, _: CurrentUser) -> IngredientDuplicateList:
    """Pairs of ingredients that look like one food entered twice (#346)."""
    pairs = await ingredient_duplicates.find_duplicates(db)

    def side(s: ingredient_duplicates.Side) -> IngredientDuplicateSide:
        return IngredientDuplicateSide(
            id=s.id, name=s.name, products=s.products, standard=s.standard
        )

    return IngredientDuplicateList(
        items=[
            IngredientDuplicatePairOut(
                a=side(p.a), b=side(p.b), reasons=p.reasons, keep_id=p.keep.id
            )
            for p in pairs
        ]
    )


@router.post("/ingredients/duplicates/distinct", status_code=204)
async def ingredient_pair_distinct(body: DistinctIn, user: CurrentUser, db: DbSession) -> None:
    """ "Not the same": the pair is never offered again, in either order (#346)."""
    await ingredient_duplicates.mark_distinct(db, user, body.a, body.b)
