"""Purchases, price observations, review, and price-book views (Phase 2A/2B/2D/2E)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, DbSession, Idempotency
from app.schemas.pricebook_views import (
    BrandScope,
    CheapestOut,
    CompareIn,
    CompareOut,
    IngredientPriceHistory,
    LocationPanel,
    OfferList,
    OrganicScope,
    ProductHistory,
)
from app.schemas.purchases import (
    LastUnitOut,
    LineAdd,
    LineDecision,
    LineEdit,
    LineKeepingIn,
    LineMerge,
    LineOut,
    LinesReplace,
    ManualPurchaseIn,
    NeedsBridgeItem,
    NeedsBridgeList,
    ObservationCreate,
    ObservationList,
    ObservationOut,
    PurchaseHeaderEdit,
    PurchaseList,
    PurchaseOut,
    RecomputeOut,
    RememberBarcodeOut,
    RememberCodeIn,
    RememberCodeOut,
    RememberStoreCodeIn,
    RemovalOut,
    RemovedOut,
    StoreCodeOfferOut,
    StoreCodeOfferResponse,
    UnreadRowIn,
    VoidIn,
)
from app.services import (
    catalog,
    line_barcodes,
    new_products,
    pricebook,
    pricebook_views,
    product_same,
    purchases,
    regular_prices,
    removal,
    reread,
    resolution,
    review,
    spelling,
    store_codes,
    supplies,
    unit_display,
    unit_switch,
    user_settings,
    waiting_lines,
)

router = APIRouter(tags=["purchases"])


def observation_out(o, mass: str | None = None, regular=None) -> ObservationOut:
    """An observation; ``mass`` is its ingredient's display weight unit (issue 245),
    ``regular`` its regular price when its receipt row proves one (issue 381)."""
    return ObservationOut(
        id=o.id,
        product={
            "id": o.product.id,
            "name": o.product.name,
            "brand": o.product.brand,
            "pack_qty": o.product.pack_qty,
            "pack_unit": o.product.pack_unit,
            "pack_count": o.product.pack_count,
            "piece_name": o.product.piece_name,
            "ingredient": {
                "id": o.product.ingredient.id,
                "name": o.product.ingredient.name,
                "canonical_unit": o.product.ingredient.canonical_unit,
                "category": o.product.ingredient.category,
            },
        },
        vendor_location={
            "id": o.vendor_location.id,
            "name": o.vendor_location.name,
            "vendor": {
                "id": o.vendor_location.vendor.id,
                "name": o.vendor_location.vendor.name,
                "kind": o.vendor_location.vendor.kind,
                "price_scope": o.vendor_location.vendor.price_scope,
            },
        },
        purchase_line_id=o.purchase_line_id,
        purchase_id=o.purchase_id,
        observed_at=o.observed_at,
        price=o.price,
        qty=o.qty,
        unit=o.unit,
        is_promo=o.is_promo or regular is not None,
        regular_price=regular.price if regular is not None else None,
        source=o.source,
        listing_id=o.listing_id,
        voided=o.void is not None,
        void_reason=o.void.reason if o.void is not None else None,
        norm=_norm_out(o.norm, mass),
        created_at=o.created_at,
    )


def _norm_out(norm, mass: str | None) -> dict | None:
    """The stored normalization, with its price as shown (issue 245)."""
    if norm is None:
        return None
    shown = unit_display.shown(norm.norm_unit_price, norm.norm_unit, mass)
    return {
        "status": norm.status,
        "canonical_qty": norm.canonical_qty,
        "norm_unit": norm.norm_unit,
        "norm_unit_price": norm.norm_unit_price,
        "display_unit_price": shown.price if shown else None,
        "display_unit": shown.unit if shown else None,
        "bridge_kind": norm.bridge_kind,
        "bridge_source": norm.bridge_source,
        "bridge_confirmed": norm.bridge_confirmed,
        "convert_version": norm.convert_version,
        "computed_at": norm.computed_at,
    }


async def _observation_mass(db, o) -> str | None:
    iid = o.product.ingredient_id
    return (await unit_display.mass_units(db, [iid])).get(iid)


@router.get("/price-observations", response_model=ObservationList)
async def list_observations(
    _: CurrentUser,
    db: DbSession,
    product_id: uuid.UUID | None = None,
    vendor_location_id: uuid.UUID | None = None,
    include_voided: bool = False,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
) -> ObservationList:
    rows, next_cursor = await pricebook.list_observations(
        db,
        product_id=product_id,
        vendor_location_id=vendor_location_id,
        include_voided=include_voided,
        limit=limit,
        cursor=cursor,
    )
    masses = await unit_display.mass_units(db, {o.product.ingredient_id for o in rows})
    found = await regular_prices.regular_prices(db, (o.id for o in rows))
    return ObservationList(
        items=[
            observation_out(o, masses.get(o.product.ingredient_id), found.get(o.id)) for o in rows
        ],
        next_cursor=next_cursor,
    )


@router.post(
    "/price-observations", response_model=ObservationOut, status_code=status.HTTP_201_CREATED
)
async def create_observation(
    payload: ObservationCreate, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    """A shelf price: the simplest producer of observations (capture contract)."""
    if guard.replay is not None:
        return guard.replay
    o = await pricebook.observe(
        db,
        product_id=payload.product_id,
        vendor_location_id=payload.vendor_location_id,
        price=payload.price,
        qty=payload.qty,
        unit=payload.unit,
        source="shelf",
        entered_by=user,
        is_promo=payload.is_promo,
        observed_at=payload.observed_at,
    )
    await db.commit()
    mass = await _observation_mass(db, o)
    return await guard.commit(201, observation_out(o, mass).model_dump(mode="json"))


@router.get("/price-observations/{observation_id}", response_model=ObservationOut)
async def get_observation(
    observation_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> ObservationOut:
    o = await pricebook.get_observation(db, observation_id)
    found = await regular_prices.regular_prices(db, [o.id])
    return observation_out(o, await _observation_mass(db, o), found.get(o.id))


@router.post("/price-observations/{observation_id}/void", response_model=ObservationOut)
async def void_observation(
    observation_id: uuid.UUID, payload: VoidIn, user: CurrentUser, db: DbSession
) -> ObservationOut:
    observation = await pricebook.void(db, observation_id, payload.reason, user)
    await db.commit()
    return observation_out(observation, await _observation_mass(db, observation))


@router.get("/price-book/needs-bridge", response_model=NeedsBridgeList)
async def needs_bridge(_: CurrentUser, db: DbSession) -> NeedsBridgeList:
    rows = await pricebook.needs_bridge(db)
    liquids = await unit_switch.volume_only(
        db, {r["ingredient_id"] for r in rows if r["status"] == "no_density"}
    )
    standard = await unit_switch.standard_switches(db, {r["ingredient_id"] for r in rows})
    items = [
        NeedsBridgeItem(
            ingredient={
                "id": r["ingredient_id"],
                "name": r["ingredient_name"],
                "canonical_unit": r["canonical_unit"],
                "category": r["category"],
            },
            product={
                "id": r["product_id"],
                "name": r["name"],
                "brand": r["brand"],
                "pack_qty": r["pack_qty"],
                "pack_unit": r["pack_unit"],
                "ingredient": {
                    "id": r["ingredient_id"],
                    "name": r["ingredient_name"],
                    "canonical_unit": r["canonical_unit"],
                    "category": r["category"],
                },
            },
            status=r["status"],
            observation_count=r["observation_count"],
            price_count=r["price_count"],
            recipe_count=r["recipe_count"],
            bought_days=r["bought_days"],
            worth_doing=r["worth_doing"],
            latest_observed_at=r["latest_observed_at"],
            switch_to_ml=r["status"] == "no_density"
            and r["ingredient_id"] in liquids
            and r["ingredient_id"] not in standard,
            standard_switch=(
                {"unit": v[0], "key": v[1], "skipped": v[2]}
                if (v := standard.get(r["ingredient_id"]))
                else None
            ),
        )
        for r in rows
    ]
    return NeedsBridgeList(items=items)


@router.post("/price-book/recompute", response_model=RecomputeOut)
async def recompute(_: CurrentUser, db: DbSession) -> RecomputeOut:
    return RecomputeOut(recomputed=await pricebook.recompute_all(db))


# --- purchases --------------------------------------------------------------


async def purchase_out(
    db, purchase, names: dict[uuid.UUID, str] | None = None, *, detail: bool = True
) -> PurchaseOut:
    """`names` maps resolver ids to display names; a list passes one lookup for its page.

    A list passes ``detail=False``: the removal preview, the recorded flags and
    the removed-line count cost queries per row and no list shows them.
    """
    live = await purchases.live_observations(db, purchase)
    offers = await resolution.code_offers(db, purchase) if detail else {}
    barcodes = await line_barcodes.for_purchase(db, purchase) if detail else {}
    if names is None:
        names = await purchases.resolver_names(db, [purchase])
    recorded = await purchases.recorded_lines(db, purchase.lines) if detail else None
    vocab = await spelling.vocabulary(db) if detail and purchase.status == "draft" else None
    lines = [
        LineOut(
            id=line.id,
            seq=line.seq,
            raw_text=line.raw_text,
            line_kind=line.line_kind,
            product=(
                {
                    "id": line.product.id,
                    "name": line.product.name,
                    "brand": line.product.brand,
                    "pack_qty": line.product.pack_qty,
                    "pack_unit": line.product.pack_unit,
                    "category": line.product.ingredient.category,
                    "canonical_unit": line.product.ingredient.canonical_unit,
                }
                if line.product is not None
                else None
            ),
            parent_line_id=line.parent_line_id,
            qty=line.qty,
            unit=line.unit,
            unit_price=line.unit_price,
            line_total=line.line_total,
            resolution=line.resolution,
            resolved_by=line.resolved_by,
            resolved_by_name=names.get(line.resolved_by) if line.resolved_by else None,
            resolution_confidence=line.resolution_confidence,
            flags=line.flags,
            observation_id=live.get(line.id),
            raw_text_norm=line.raw_text_norm,
            printed_text=line.printed_text,
            in_price_amount=line.in_price_amount,
            spelling=spelling.suggest(line.raw_text, vocab)
            if vocab and line.line_kind == "item"
            else [],
            suggestions=line.suggestions or [],
            recorded=None if recorded is None else line.id in recorded,
            code_offer=offers.get(line.id),  # type: ignore[arg-type]
            barcode=barcodes[line.id].barcode if line.id in barcodes else None,
            barcode_offered=line.id in barcodes and barcodes[line.id].offered,
            stored_in=line.stored_in,  # type: ignore[arg-type]
            best_by=line.best_by,
            best_by_source=line.best_by_source,  # type: ignore[arg-type]
            supply_category=line.supply_category,  # type: ignore[arg-type]
        )
        for line in purchase.lines
    ]
    plan = None
    if detail and purchase.status != "voided":
        found = await removal.removal_plan(db, purchase)
        plan = RemovalOut(
            outcome=found.outcome, prices=found.prices, photo=found.photo, blocked=found.blocked
        )
    location = purchase.vendor_location
    check = purchases.reading_check(purchase)
    return PurchaseOut(
        id=purchase.id,
        vendor_location=(
            {
                "id": location.id,
                "name": location.name,
                "vendor": {
                    "id": location.vendor.id,
                    "name": location.vendor.name,
                    "kind": location.vendor.kind,
                    "price_scope": location.vendor.price_scope,
                },
            }
            if location is not None
            else None
        ),
        receipt_document_id=purchase.receipt_document_id,
        purchased_at=purchase.purchased_at,
        subtotal=purchase.subtotal,
        tax=purchase.tax,
        total=purchase.total,
        computed_total=purchases.computed_total(purchase),
        lines_total=check.lines_total,
        trust=check.trust,
        gap=purchases.reading_gap(check),
        held=check.held,
        status=purchase.status,
        source=purchase.source,
        flags=purchase.flags,
        printed_checks=purchase.printed_checks,  # type: ignore[arg-type]
        ledger_txn_ref=purchase.ledger_txn_ref,
        trip_plan_id=purchase.trip_plan_id,
        lines=lines,
        created_at=purchase.created_at,
        updated_at=purchase.updated_at,
        voided_at=purchase.voided_at,
        voided_by_name=names.get(purchase.voided_by) if purchase.voided_by else None,
        removal=plan,
        voided_prices=(
            await removal.prices_voided_by_removal(db, purchase.id)
            if detail and purchase.status == "voided"
            else None
        ),
        restore_blocked=(
            await removal.restore_blocked(db, purchase)
            if detail and purchase.status == "voided"
            else None
        ),
        removed_line_count=await purchases.removed_line_count(db, purchase.id) if detail else None,
        reread=await reread.state(db, purchase) if detail else None,  # type: ignore[arg-type]
        supply_total=supplies.supply_total(purchase),
    )


@router.get("/purchases", response_model=PurchaseList)
async def list_purchases(
    _: CurrentUser,
    db: DbSession,
    vendor_location_id: uuid.UUID | None = None,
    trip_plan_id: Annotated[
        uuid.UUID | None, Query(description='the purchases "Done here" recorded for one plan')
    ] = None,
    status_filter: str | None = Query(default=None, alias="status"),
    source: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    sort: purchases.PurchaseSort = "date",
    direction: Annotated[purchases.SortDir, Query(alias="dir")] = "desc",
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
) -> PurchaseList:
    rows, next_cursor = await purchases.list_purchases(
        db,
        vendor_location_id=vendor_location_id,
        trip_plan_id=trip_plan_id,
        status=status_filter,
        source=source,
        q=q,
        sort=sort,
        direction=direction,
        limit=limit,
        cursor=cursor,
    )
    names = await purchases.resolver_names(db, rows)
    return PurchaseList(
        items=[await purchase_out(db, p, names, detail=False) for p in rows],
        next_cursor=next_cursor,
    )


@router.post("/purchases", response_model=PurchaseOut, status_code=status.HTTP_201_CREATED)
async def create_purchase(
    payload: ManualPurchaseIn, user: CurrentUser, db: DbSession, guard: Idempotency
) -> JSONResponse:
    if guard.replay is not None:
        return guard.replay
    purchase = await purchases.create_manual(db, user, payload)
    return await guard.commit(201, (await purchase_out(db, purchase)).model_dump(mode="json"))


@router.get("/purchases/{purchase_id}", response_model=PurchaseOut)
async def get_purchase(purchase_id: uuid.UUID, _: CurrentUser, db: DbSession) -> PurchaseOut:
    return await purchase_out(db, await purchases.get_purchase(db, purchase_id))


@router.put("/purchases/{purchase_id}", response_model=PurchaseOut)
async def update_purchase(
    purchase_id: uuid.UUID, payload: ManualPurchaseIn, user: CurrentUser, db: DbSession
) -> PurchaseOut:
    return await purchase_out(db, await purchases.update_manual(db, user, purchase_id, payload))


@router.post("/purchases/{purchase_id}/remove", response_model=RemovedOut)
async def remove_purchase(purchase_id: uuid.UUID, user: CurrentUser, db: DbSession) -> RemovedOut:
    """Delete a purchase that never reached the price book, or void one that did (#74)."""
    done = await removal.remove_purchase(db, user, purchase_id)
    return RemovedOut(
        outcome=done.outcome,
        photo_deleted=done.photo_deleted,
        purchase=await purchase_out(db, done.purchase) if done.purchase is not None else None,
    )


@router.post("/purchases/{purchase_id}/restore", response_model=PurchaseOut)
async def restore_purchase(purchase_id: uuid.UUID, _: CurrentUser, db: DbSession) -> PurchaseOut:
    """Bring a removed (voided) purchase back to review; committing records its prices anew."""
    return await purchase_out(db, await removal.restore_purchase(db, purchase_id))


def _offer_out(offer: store_codes.StoreCodeOffer) -> StoreCodeOfferOut:
    return StoreCodeOfferOut(
        code=offer.code,
        location_id=offer.location_id,
        location_name=offer.location_name,
        printed_line=offer.printed_line,
    )


@router.get("/purchases/{purchase_id}/store-code-offer", response_model=StoreCodeOfferResponse)
async def store_code_offer(
    purchase_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> StoreCodeOfferResponse:
    """The store code the receipt printed, when review may offer to remember it (1F)."""
    offer = await store_codes.get_offer(db, purchase_id)
    return StoreCodeOfferResponse(offer=_offer_out(offer) if offer is not None else None)


@router.post("/purchases/{purchase_id}/remember-store-code", response_model=StoreCodeOfferOut)
async def remember_store_code(
    purchase_id: uuid.UUID, payload: RememberStoreCodeIn, _: CurrentUser, db: DbSession
) -> StoreCodeOfferOut:
    """Append the offered code to the purchase's location; 409 if it is no longer offered."""
    return _offer_out(await store_codes.remember(db, purchase_id, payload.code))


@router.get("/products/{product_id}/last-purchase-unit", response_model=LastUnitOut)
async def last_purchase_unit(product_id: uuid.UUID, _: CurrentUser, db: DbSession) -> LastUnitOut:
    return LastUnitOut(unit=await purchases.last_purchase_unit(db, product_id))


# --- review (2D) ------------------------------------------------------------


@router.patch("/purchases/{purchase_id}", response_model=PurchaseOut)
async def edit_header(
    purchase_id: uuid.UUID, payload: PurchaseHeaderEdit, _: CurrentUser, db: DbSession
) -> PurchaseOut:
    return await purchase_out(db, await review.edit_header(db, purchase_id, payload))


@router.post("/purchases/{purchase_id}/lines", response_model=PurchaseOut, status_code=201)
async def add_line(
    purchase_id: uuid.UUID, payload: LineAdd, _: CurrentUser, db: DbSession
) -> PurchaseOut:
    return await purchase_out(db, await review.add_line(db, purchase_id, payload))


@router.post("/purchases/{purchase_id}/unread-rows", response_model=PurchaseOut)
async def settle_unread_row(
    purchase_id: uuid.UUID, payload: UnreadRowIn, _: CurrentUser, db: DbSession
) -> PurchaseOut:
    """Answer a row the reader did not read as a line: not needed, or open again (#676)."""
    return await purchase_out(
        db, await review.settle_unread_row(db, purchase_id, payload.row, payload.not_needed)
    )


@router.put("/purchases/{purchase_id}/lines", response_model=PurchaseOut)
async def replace_lines(
    purchase_id: uuid.UUID, payload: LinesReplace, user: CurrentUser, db: DbSession
) -> PurchaseOut:
    """Save every line of a draft at once ("Correct the lines", #182)."""
    return await purchase_out(db, await review.replace_lines(db, user, purchase_id, payload))


@router.patch("/purchases/{purchase_id}/lines/{line_id}", response_model=PurchaseOut)
async def edit_line(
    purchase_id: uuid.UUID, line_id: uuid.UUID, payload: LineEdit, _: CurrentUser, db: DbSession
) -> PurchaseOut:
    return await purchase_out(db, await review.edit_line(db, purchase_id, line_id, payload))


@router.put("/purchases/{purchase_id}/lines/{line_id}/keeping", response_model=PurchaseOut)
async def set_line_keeping(
    purchase_id: uuid.UUID,
    line_id: uuid.UUID,
    payload: LineKeepingIn,
    _: CurrentUser,
    db: DbSession,
) -> PurchaseOut:
    """Move a line to another place, or give or clear its best-by date (2Q)."""
    return await purchase_out(db, await review.set_keeping(db, purchase_id, line_id, payload))


@router.delete("/purchases/{purchase_id}/lines/{line_id}", response_model=PurchaseOut)
async def delete_line(
    purchase_id: uuid.UUID, line_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> PurchaseOut:
    return await purchase_out(db, await review.delete_line(db, user, purchase_id, line_id))


@router.post("/purchases/{purchase_id}/lines/{line_id}/merge", response_model=PurchaseOut)
async def merge_line(
    purchase_id: uuid.UUID,
    line_id: uuid.UUID,
    payload: LineMerge,
    user: CurrentUser,
    db: DbSession,
) -> PurchaseOut:
    return await purchase_out(db, await review.merge_line(db, user, purchase_id, line_id, payload))


@router.post("/purchases/{purchase_id}/lines/{line_id}/resolve", response_model=PurchaseOut)
async def resolve_line(
    purchase_id: uuid.UUID,
    line_id: uuid.UUID,
    payload: LineDecision,
    user: CurrentUser,
    db: DbSession,
) -> PurchaseOut:
    product_id = payload.product_id
    if payload.product is not None:
        await product_same.refuse_same(db, payload.product)
        per_weight = await new_products.lines_per_weight(db, [line_id])
        product = await catalog.create_product(db, payload.product, per_weight=per_weight)
        product_id = product.id
    purchase = await resolution.decide_line(
        db,
        user,
        purchase_id,
        line_id,
        product_id=product_id,
        ignore=payload.ignore,
        supply_category=payload.supply_category,
        accepted_kind=payload.accepted_kind,
    )
    # Queued lines with the wording just learned resolve with it; a draft's wait for
    # its commit, so an answer changed during review never reaches them (#589).
    also = 0
    if purchase.status == "committed":
        also = await waiting_lines.match_wording(db, user, committed=purchase)
    # Other queued lines with the new product's barcode resolve with it.
    if payload.product is not None and payload.product.barcode and product_id is not None:
        await waiting_lines.match_waiting(db, user, product_id)
    out = await purchase_out(db, await purchases.get_purchase(db, purchase_id))
    out.also_matched = also
    return out


@router.post("/purchases/{purchase_id}/lines/{line_id}/re-resolve", response_model=PurchaseOut)
async def re_resolve_line(
    purchase_id: uuid.UUID, line_id: uuid.UUID, _: CurrentUser, db: DbSession
) -> PurchaseOut:
    return await purchase_out(db, await review.re_resolve_line(db, purchase_id, line_id))


@router.post("/purchases/{purchase_id}/commit", response_model=PurchaseOut)
async def commit_purchase(purchase_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PurchaseOut:
    """Commit, then resolve the queued lines, this purchase's included, that read as
    wording now learned (``also_matched``, #589)."""
    purchase = await resolution.commit_purchase(db, user, purchase_id)
    also = await waiting_lines.match_wording(db, user, committed=purchase)
    out = await purchase_out(db, await purchases.get_purchase(db, purchase_id))
    out.also_matched = also
    return out


@router.post("/purchases/{purchase_id}/reopen", response_model=PurchaseOut)
async def reopen_purchase(purchase_id: uuid.UUID, _: CurrentUser, db: DbSession) -> PurchaseOut:
    return await purchase_out(db, await resolution.reopen_purchase(db, purchase_id))


# --- price book views (2E) --------------------------------------------------


@router.get("/products/{product_id}/prices", response_model=ProductHistory)
async def product_prices(
    product_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    include_posted: bool = Query(default=False, description="also count posted web prices (2L)"),
) -> ProductHistory:
    await catalog.get_product(db, product_id)
    return ProductHistory(
        **await pricebook_views.product_history(db, product_id, include_posted=include_posted)
    )


@router.get("/ingredients/{ingredient_id}/price-history", response_model=IngredientPriceHistory)
async def ingredient_price_history(
    ingredient_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    days: int = Query(default=90, ge=1, le=365),
    include_posted: bool = Query(default=False, description="also count posted web prices (2L)"),
) -> IngredientPriceHistory:
    await catalog.get_ingredient(db, ingredient_id)
    return IngredientPriceHistory(
        **await pricebook_views.ingredient_history(
            db, ingredient_id, days, include_posted=include_posted
        )
    )


@router.get("/ingredients/{ingredient_id}/offers", response_model=OfferList)
async def ingredient_offers(
    ingredient_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    min_quality: int | None = Query(default=None, ge=1, le=5),
    exclude_stale: bool = False,
    exclude_promo: bool = False,
    include_posted: bool = Query(default=False, description="also count posted web prices (2L)"),
    brand_scope: Annotated[
        BrandScope, Query(description="all offers, store brands only, or national only (2R)")
    ] = "all",
    organic_scope: Annotated[
        OrganicScope, Query(description="all offers, organic only, or conventional only")
    ] = "all",
) -> OfferList:
    await catalog.get_ingredient(db, ingredient_id)
    items = await pricebook_views.ingredient_offers(
        db,
        ingredient_id,
        min_quality=min_quality,
        exclude_stale=exclude_stale,
        exclude_promo=exclude_promo,
        include_posted=include_posted,
        brand_scope=brand_scope,
        organic_scope=organic_scope,
    )
    return OfferList(items=items, stale_after_days=pricebook_views.stale_after_days())


@router.post("/price-book/compare", response_model=CompareOut)
async def compare(payload: CompareIn, _: CurrentUser, db: DbSession) -> CompareOut:
    if payload.home_base_id is not None:
        await user_settings.require_home_base(db, payload.home_base_id)
    result = await pricebook_views.compare(
        db,
        payload.ingredient_ids,
        min_quality=payload.min_quality,
        exclude_stale=payload.exclude_stale,
        exclude_promo=payload.exclude_promo,
        include_posted=payload.include_posted,
        brand_scope=payload.brand_scope,
        organic_scope=payload.organic_scope,
        home_base_id=payload.home_base_id,
    )
    return CompareOut(**result, stale_after_days=pricebook_views.stale_after_days())


@router.get("/vendor-locations/{location_id}/price-panel", response_model=LocationPanel)
async def location_price_panel(
    location_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    days: int = Query(30, ge=1, le=3650),
    include_posted: bool = Query(default=False, description="also count posted web prices (2L)"),
) -> LocationPanel:
    return LocationPanel(
        **await pricebook_views.location_panel(db, location_id, days, include_posted=include_posted)
    )


@router.get("/price-book/cheapest", response_model=CheapestOut)
async def cheapest(
    _: CurrentUser,
    db: DbSession,
    ingredient_id: uuid.UUID,
    min_quality: int | None = Query(default=None, ge=1, le=5),
    exclude_stale: bool = False,
    include_posted: bool = Query(default=False, description="also count posted web prices (2L)"),
) -> CheapestOut:
    ingredient = await catalog.get_ingredient(db, ingredient_id)
    items = await pricebook_views.cheapest_by_location(
        db,
        ingredient_id,
        min_quality=min_quality,
        exclude_stale=exclude_stale,
        include_posted=include_posted,
    )
    return CheapestOut(
        items=items,
        # The pins' unit: the canonical one, or per bunch when nothing else is priced.
        unit=items[0]["norm_unit"] if items else ingredient.canonical_unit,
        display_unit=items[0]["display_unit"] if items else None,
    )


@router.post(
    "/purchases/{purchase_id}/lines/{line_id}/remember-code", response_model=RememberCodeOut
)
async def remember_line_code(
    purchase_id: uuid.UUID,
    line_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    body: RememberCodeIn | None = None,
) -> RememberCodeOut:
    """Remember the line's code for its product at this vendor (04, 2K).

    A weighed code other wording also prints answers 409 ``code_shared`` until
    ``shared_ok``; waiting lines that read differently are listed, not identified.
    """
    shared_ok = body.shared_ok if body is not None else False
    found = await resolution.remember_code(db, purchase_id, line_id, shared_ok=shared_ok)
    scheme, value, product_id = found.scheme, found.value, found.product_id
    held: list[dict] = []
    await waiting_lines.match_waiting(db, user, product_id, held)
    return RememberCodeOut(scheme=scheme, value=value, product_id=product_id, held=held)  # type: ignore[arg-type]


@router.post(
    "/purchases/{purchase_id}/lines/{line_id}/remember-barcode", response_model=RememberBarcodeOut
)
async def remember_line_barcode(
    purchase_id: uuid.UUID, line_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> RememberBarcodeOut:
    """Remember the barcode the line prints for its product, at every store (04, 2K)."""
    product_id, barcode = await line_barcodes.remember(db, purchase_id, line_id)
    await waiting_lines.match_waiting(db, user, product_id)
    return RememberBarcodeOut(barcode=barcode, product_id=product_id)
