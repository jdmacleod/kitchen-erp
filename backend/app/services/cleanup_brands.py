"""Tidy the catalog: a packed produce product whose page named a brand that was dropped.

Accepting a page used to drop every brand on produce, a packed product's too (issue 694).
The accepted proposal still has the page's brand, so it is offered back by the rule that
new products follow (``new_products.why_dropped``). A brand a person cleared or changed
on the review page is theirs, and isn't offered.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import categories
from app.catalog import proposals as merging
from app.models import Product, ProductProposal
from app.schemas.catalog import ProductUpdate
from app.services import brands, catalog, new_products
from app.services.cleanup_suggestion import Suggestion, suggestion_key


def _bare(p: Any) -> bool:
    """Packed produce with no brand."""
    packed = new_products.is_packed(p.pack_qty, p.pack_unit, per_weight=p.kind == "random_weight")
    return not p.brand and packed and categories.is_produce(p.category, p.ingredient_name)


async def page_brands(db: AsyncSession, rows: list, stores: set[str]) -> list[Suggestion]:
    """The brand each such product's page named. ``rows`` are the active products."""
    bare = {p.id: p for p in rows if _bare(p)}
    if not bare:
        return []
    found = await db.execute(
        select(ProductProposal.product_id, ProductProposal.fields, ProductProposal.price)
        .where(
            ProductProposal.product_id.in_(bare),
            ProductProposal.status == "accepted",
            ProductProposal.result["created"].as_boolean(),
        )
        .order_by(ProductProposal.decided_at)
    )
    named: dict[uuid.UUID, str] = {}
    for product_id, fields, price in found.tuples():
        brand = str(merging.value(fields, "brand") or "").strip()
        if brand and not (
            new_products.by_person(fields) or new_products.sold_by_weight(fields, price)
        ):
            named[product_id] = brand
    houses = await brands.families_of(db, set(named.values()))
    out = []
    for product_id, brand in named.items():
        house = brand in houses
        if new_products.why_dropped(brand, stores, house=house, packed=True, typed=False):
            continue
        p = bare[product_id]
        out.append(
            Suggestion(
                suggestion_key("product_page_brand", product_id, brand),
                "product_page_brand",
                product_id,
                p.name,
                "no brand",
                f"brand “{brand}”" + (", a store brand" if house else ""),
                "the page it was saved from names this brand, and it is sold packed",
                brand,
                # A page may put any word in its brand; a listed house brand is known.
                confidence="sure" if house else "guess",
            )
        )
    return out


async def apply(db: AsyncSession, product_id: uuid.UUID, brand: str) -> None:
    """Give the product its brand, and the kind that goes with it."""
    product = await db.get(Product, product_id)
    assert product is not None  # noqa: S101 - the finder just listed it
    change = ProductUpdate(brand=brand)
    if product.kind in ("loose", "branded"):
        kind = await new_products.kind_for(db, brand, None)
        change = ProductUpdate(brand=brand, kind=kind)  # type: ignore[arg-type]
    await catalog.update_product(db, product_id, change)
