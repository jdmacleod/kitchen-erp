"""Ingredients, measures, products, typeahead, USDA suggestions, bridge bench (Phase 1C)."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, DbSession, Idempotency
from app.catalog.categories import CategoryKey
from app.schemas.catalog import (
    CategorySuggestionOut,
    ConformedNameOut,
    ConvertIn,
    ConvertOut,
    DistinctIn,
    DuplicateList,
    DuplicatePairOut,
    IngredientCreate,
    IngredientList,
    IngredientOut,
    IngredientSearchOut,
    IngredientUpdate,
    MeasureCreate,
    MeasureOut,
    MeasureUpdate,
    ProductCreate,
    ProductList,
    ProductMergeIn,
    ProductMergeOut,
    ProductOut,
    ProductUpdate,
    SearchOut,
    ShortNameOut,
    UsdaSuggestionList,
)
from app.schemas.product_codes import ProductCodeList, ProductCodeOut
from app.services import (
    catalog,
    ingredient_category,
    ingredient_made_by,
    ingredient_names,
    ingredient_parent,
    product_codes,
    product_duplicates,
    product_merge,
    product_same,
    product_short_names,
    proposals,
    unit_switch,
    usda,
    waiting_lines,
)

router = APIRouter(tags=["catalog"])


# --- ingredients ------------------------------------------------------------


@router.get("/ingredients", response_model=IngredientList)
async def list_ingredients(
    _: CurrentUser,
    db: DbSession,
    q: str | None = None,
    include_inactive: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
) -> IngredientList:
    rows, next_cursor = await catalog.list_ingredients(
        db, q=q, include_inactive=include_inactive, limit=limit, cursor=cursor
    )
    return IngredientList(
        items=[IngredientOut.model_validate(r) for r in rows], next_cursor=next_cursor
    )


@router.post("/ingredients", response_model=IngredientOut, status_code=status.HTTP_201_CREATED)
async def create_ingredient(
    payload: IngredientCreate, _: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    if guard.replay is not None:
        return guard.replay
    row = await catalog.create_ingredient(db, payload)
    return await guard.commit(201, IngredientOut.model_validate(row).model_dump(mode="json"))


@router.get("/ingredients/search", response_model=IngredientSearchOut)
async def search_ingredients(
    db: DbSession,
    _: CurrentUser,
    q: str = Query(..., min_length=1, max_length=200),
    include_standard: bool = False,
    limit: int = Query(10, ge=1, le=50),
) -> IngredientSearchOut:
    """Ingredients by name or other spelling, best first; standard names on request (1G)."""
    items = await catalog.search_ingredients(db, q, include_standard=include_standard, limit=limit)
    return IngredientSearchOut(items=items)


@router.get("/ingredients/conformed-name", response_model=ConformedNameOut)
async def conformed_name(
    db: DbSession, _: CurrentUser, name: str = Query(..., min_length=1, max_length=200)
) -> ConformedNameOut:
    """A typed ingredient name as the 1G rules write it, and why, for the form's preview (#345)."""
    found = await ingredient_names.preview(db, name)
    return ConformedNameOut(name=found.name, changes=found.changes)


@router.get("/ingredients/category-suggestion", response_model=CategorySuggestionOut)
async def category_suggestion(
    db: DbSession,
    _: CurrentUser,
    name: str = Query(..., min_length=1, max_length=200),
    fdc_id: int | None = Query(None, ge=1),
    proposal_id: uuid.UUID | None = None,
) -> CategorySuggestionOut:
    """The likeliest category for a new ingredient, to prefill its picker (#344)."""
    found = await ingredient_category.suggest(db, name, fdc_id=fdc_id, proposal_id=proposal_id)
    return CategorySuggestionOut(category=found.category, source=found.source)


@router.get("/ingredients/in-text", response_model=IngredientSearchOut)
async def ingredients_in_text(
    db: DbSession,
    _: CurrentUser,
    text: str = Query(..., min_length=1, max_length=200),
) -> IngredientSearchOut:
    """Ingredients a receipt line names outright, for a new product's picker (#88)."""
    return IngredientSearchOut(items=await catalog.ingredients_in_text(db, text))


@router.get("/ingredients/{ingredient_id}", response_model=IngredientOut)
async def get_ingredient(ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession) -> IngredientOut:
    return await ingredient_made_by.detail_out(db, await catalog.get_ingredient(db, ingredient_id))


@router.patch("/ingredients/{ingredient_id}", response_model=IngredientOut)
async def update_ingredient(
    ingredient_id: uuid.UUID, payload: IngredientUpdate, _: CurrentUser, db: DbSession
) -> IngredientOut:
    """409 measures_in_old_unit: a unit change while measures in the old unit exist.

    ``made_by_recipe_id`` (#526): 422 ``recipe_not_found``, ``recipe_missing`` or
    ``recipe_unreadable``. The link commits first; the recipes on the ingredient
    then recompute in their own transaction (``recomputed``, ``recompute_failed``),
    and a link that closes a cycle is kept with a ``recipe_cycle`` warning.
    """
    await unit_switch.guard_unit_change(db, ingredient_id, payload)
    row = await catalog.update_ingredient(db, ingredient_id, payload)
    if "made_by_recipe_id" not in payload.model_fields_set:
        return await ingredient_made_by.detail_out(db, row)
    return await ingredient_made_by.after_link(db, row)


@router.post("/ingredients/{ingredient_id}/deactivate", response_model=IngredientOut)
async def deactivate_ingredient(
    ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> IngredientOut:
    return IngredientOut.model_validate(
        await catalog.set_ingredient_active(db, ingredient_id, False)
    )


@router.post("/ingredients/{ingredient_id}/activate", response_model=IngredientOut)
async def activate_ingredient(
    ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> IngredientOut:
    return IngredientOut.model_validate(
        await catalog.set_ingredient_active(db, ingredient_id, True)
    )


@router.post("/ingredients/{ingredient_id}/density/confirm", response_model=IngredientOut)
async def confirm_density(ingredient_id: uuid.UUID, _: CurrentUser, db: DbSession) -> IngredientOut:
    return IngredientOut.model_validate(await catalog.confirm_density(db, ingredient_id))


@router.post("/ingredients/{ingredient_id}/convert", response_model=ConvertOut)
async def convert_bench(
    ingredient_id: uuid.UUID, payload: ConvertIn, _: CurrentUser, db: DbSession
) -> ConvertOut:
    return await catalog.bench(db, ingredient_id, payload)


# --- measures ---------------------------------------------------------------


@router.post(
    "/ingredients/{ingredient_id}/measures",
    response_model=MeasureOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_measure(
    ingredient_id: uuid.UUID, payload: MeasureCreate, _: CurrentUser, db: DbSession
) -> MeasureOut:
    return MeasureOut.model_validate(await catalog.add_measure(db, ingredient_id, payload))


@router.patch("/measures/{measure_id}", response_model=MeasureOut)
async def update_measure(
    measure_id: uuid.UUID, payload: MeasureUpdate, _: CurrentUser, db: DbSession
) -> MeasureOut:
    return MeasureOut.model_validate(await catalog.update_measure(db, measure_id, payload))


@router.post("/measures/{measure_id}/confirm", response_model=MeasureOut)
async def confirm_measure(measure_id: uuid.UUID, _: CurrentUser, db: DbSession) -> MeasureOut:
    return MeasureOut.model_validate(await catalog.confirm_measure(db, measure_id))


@router.delete("/measures/{measure_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_measure(measure_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Response:
    await catalog.delete_measure(db, measure_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- products ---------------------------------------------------------------


@router.get("/products", response_model=ProductList)
async def list_products(
    _: CurrentUser,
    db: DbSession,
    ingredient_id: uuid.UUID | None = None,
    include_kinds: bool = Query(
        default=False, description="with ingredient_id: the products of its kinds too"
    ),
    include_inactive: bool = False,
    q: str | None = Query(
        default=None,
        min_length=1,
        max_length=200,
        description="name, brand, ingredient or barcode; ranks like /products/search, one page",
    ),
    # A category key, or "none" for products whose ingredient has no category.
    category: CategoryKey | Literal["none"] | None = None,
    barcode: str | None = Query(default=None, description="exact barcode match"),
    no_photo: bool = Query(default=False, description="only products with no main photo"),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
) -> ProductList:
    ingredient_ids = None if ingredient_id is None else [ingredient_id]
    if ingredient_ids and include_kinds:
        ingredient_ids += [k.id for k in await ingredient_parent.kinds_out(db, ingredient_ids[0])]
    rows, next_cursor = await catalog.list_products(
        db,
        barcode=barcode,
        no_photo=no_photo,
        ingredient_ids=ingredient_ids,
        include_inactive=include_inactive,
        q=q,
        category=category,
        limit=limit,
        cursor=cursor,
    )
    return ProductList(items=rows, next_cursor=next_cursor)


@router.get("/products/short-name", response_model=ShortNameOut)
async def product_short_name(
    db: DbSession,
    _: CurrentUser,
    title: str = Query(..., min_length=1, max_length=400),
    brand: str | None = Query(None, max_length=200),
    has_pack: bool = False,
    pack_unit: str | None = Query(None, max_length=16, description="the pack's unit, if any"),
) -> ShortNameOut:
    """A product title as a short name: no brand in front, no pack size (#347); no
    "bunch" when the pack is in bunches (issue 371)."""
    name = await product_short_names.suggest(
        db, title, brand, has_pack=has_pack, bunch_pack=pack_unit == "bunch"
    )
    return ShortNameOut(name=name)


@router.get("/products/search", response_model=SearchOut)
async def search_products(
    _: CurrentUser, db: DbSession, q: str = Query(min_length=1), limit: int = Query(10, ge=1, le=50)
) -> SearchOut:
    return SearchOut(items=await catalog.search_products(db, q, limit))


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreate, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    if guard.replay is not None:
        return guard.replay
    await product_same.refuse_same(db, payload)
    row = await catalog.create_product(db, payload)
    # Proposals clipped before this product existed now see it (2P).
    await proposals.rematch_pending(db, row.id)
    if payload.barcode:
        await waiting_lines.match_waiting(db, user, row.id)
    row = await catalog.get_product(db, row.id)
    return await guard.commit(201, ProductOut.model_validate(row).model_dump(mode="json"))


@router.get("/products/duplicates", response_model=DuplicateList)
async def list_duplicates(_: CurrentUser, db: DbSession) -> DuplicateList:
    """Pairs of active products that are likely the same product (2P, 03)."""
    return DuplicateList(
        items=[
            DuplicatePairOut(
                a=ProductOut.model_validate(d.a),
                b=ProductOut.model_validate(d.b),
                reasons=list(d.reasons),
            )
            for d in await product_duplicates.find_duplicates(db)
        ]
    )


@router.post("/products/duplicates/distinct", status_code=status.HTTP_204_NO_CONTENT)
async def mark_distinct(payload: DistinctIn, user: CurrentUser, db: DbSession) -> None:
    """ "Not the same": remember the pair so it is never offered again."""
    await product_duplicates.mark_distinct(db, user, payload.a, payload.b)


@router.get("/products/{product_id}", response_model=ProductOut)
async def get_product(product_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ProductOut:
    return ProductOut.model_validate(await catalog.get_product(db, product_id))


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: uuid.UUID, payload: ProductUpdate, user: CurrentUser, db: DbSession
) -> ProductOut:
    row = await catalog.update_product(db, product_id, payload)
    if payload.barcode:
        await waiting_lines.match_waiting(db, user, product_id)
        row = await catalog.get_product(db, product_id)
    return ProductOut.model_validate(row)


@router.post("/products/{product_id}/deactivate", response_model=ProductOut)
async def deactivate_product(product_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ProductOut:
    return ProductOut.model_validate(await catalog.set_product_active(db, product_id, False))


@router.post("/products/{product_id}/activate", response_model=ProductOut)
async def activate_product(product_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ProductOut:
    return ProductOut.model_validate(await catalog.set_product_active(db, product_id, True))


@router.post("/products/{product_id}/merge/preview", response_model=ProductMergeOut)
async def merge_product_preview(
    product_id: uuid.UUID, body: ProductMergeIn, _: CurrentUser, db: DbSession
) -> ProductMergeOut:
    """What merging this product into another would do; nothing is written (#179)."""
    done = await product_merge.merge_preview(db, body.survivor_id, product_id)
    return ProductMergeOut(**asdict(done))


@router.post("/products/{product_id}/merge", response_model=ProductMergeOut)
async def merge_product(
    product_id: uuid.UUID, body: ProductMergeIn, _: CurrentUser, db: DbSession
) -> ProductMergeOut:
    """Merge this product into ``survivor_id``: it becomes inactive, and its prices,
    codes, listings, photos and receipt wordings belong to the survivor (#179)."""
    done = await product_merge.merge(db, body.survivor_id, product_id)
    await proposals.rematch_pending(db, body.survivor_id)
    return ProductMergeOut(**asdict(done))


@router.get("/products/{product_id}/codes", response_model=ProductCodeList)
async def list_product_codes(
    product_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> ProductCodeList:
    """The codes the product is known by: its barcode, PLUs, store item numbers (1H)."""
    codes = await product_codes.list_codes(db, product_id)
    return ProductCodeList(items=[ProductCodeOut(**asdict(c)) for c in codes])


@router.delete("/products/{product_id}/codes/{code_id}", status_code=status.HTTP_204_NO_CONTENT)
async def forget_product_code(
    product_id: uuid.UUID, code_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> None:
    """Forget a remembered code (#448); lines it identified keep their product."""
    await product_codes.forget_code(db, product_id, code_id)


@router.post("/products/{product_id}/density-override/confirm", response_model=ProductOut)
async def confirm_density_override(
    product_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> ProductOut:
    return ProductOut.model_validate(await catalog.confirm_density_override(db, product_id))


# --- USDA suggestions -------------------------------------------------------


@router.get("/usda/suggestions", response_model=UsdaSuggestionList)
async def usda_suggestions(
    _: CurrentUser,
    db: DbSession,
    name: str = Query(min_length=1),
    limit: int = Query(5, ge=1, le=20),
) -> UsdaSuggestionList:
    loaded = await usda.is_loaded(db)
    items = await usda.suggest(db, name, limit) if loaded else []
    return UsdaSuggestionList(items=items, loaded=loaded)
