"""The posted prices that recipes rest on, most recipes first (07, 3D; issue 612).

A posted price is a recipe line's last resort, so a receipt or a shelf price for
one of these products replaces it everywhere at once. Read from the snapshots the
recipes list shows: the ``latest`` basis of each recipe's current content.

Only the recipe that names the product counts. One that costs from it by a
reference has no product on its own line, and is firmed up along with it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Ingredient,
    PriceObservation,
    Product,
    Recipe,
    RecipeCostLine,
    RecipeCostSnapshot,
)
from app.models.geo import Vendor, VendorLocation
from app.schemas.recipe_posted import (
    PostedPriceUse,
    PostedPriceUses,
    PostedProduct,
    PostedRecipe,
)
from app.services.pricebook_views import stale_after_days


async def posted_uses(db: AsyncSession) -> PostedPriceUses:
    snap, line, seen = RecipeCostSnapshot, RecipeCostLine, PriceObservation
    rows = await db.execute(
        select(
            Recipe.id,
            Recipe.title,
            Product.id,
            Ingredient.name,
            Vendor.name,
            seen.price,
            seen.qty,
            seen.unit,
            seen.observed_at,
            Product.name,
            Product.brand,
            Product.pack_qty,
            Product.pack_unit,
            Product.pack_count,
            Product.piece_name,
        )
        .select_from(line)
        .join(snap, snap.id == line.snapshot_id)
        .join(Recipe, Recipe.id == snap.recipe_id)
        .join(Product, Product.id == line.product_id)
        .join(Ingredient, Ingredient.id == Product.ingredient_id)
        .join(seen, seen.id == line.observation_id)
        .join(VendorLocation, VendorLocation.id == seen.vendor_location_id)
        .join(Vendor, Vendor.id == VendorLocation.vendor_id)
        .where(
            line.status == "posted",
            Recipe.status != "missing",
            snap.content_hash == Recipe.content_hash,
            snap.basis == "latest",
            snap.window_days.is_(None),
            snap.min_quality.is_(None),
        )
        # The latest basis uses one posted price a product; the newest, if two
        # recipes were costed either side of a refresh.
        .order_by(Recipe.title, Recipe.id, line.recipe_ingredient_id)
    )
    since = datetime.now(UTC) - timedelta(days=stale_after_days())
    uses: dict[uuid.UUID, PostedPriceUse] = {}
    for rid, title, pid, ingredient, store, price, qty, unit, at, *product in rows:
        name, brand, pack_qty, pack_unit, pack_count, piece_name = product
        use = uses.get(pid)
        if use is None:
            use = uses[pid] = PostedPriceUse(
                product=PostedProduct(
                    id=pid,
                    name=name,
                    brand=brand,
                    pack_qty=pack_qty,
                    pack_unit=pack_unit,
                    pack_count=pack_count,
                    piece_name=piece_name,
                ),
                ingredient_name=ingredient,
                price=price,
                qty=qty,
                unit=unit,
                store_name=store,
                observed_at=at,
                stale=at < since,
                lines=0,
                recipes=[],
            )
        elif at > use.observed_at:
            use.price, use.qty, use.unit = price, qty, unit
            use.store_name, use.observed_at, use.stale = store, at, at < since
        use.lines += 1
        if not use.recipes or use.recipes[-1].id != rid:
            use.recipes.append(PostedRecipe(id=rid, title=title))
    return PostedPriceUses(
        items=sorted(
            uses.values(),
            key=lambda u: (-len(u.recipes), -u.lines, u.product.name.lower(), str(u.product.id)),
        )
    )
