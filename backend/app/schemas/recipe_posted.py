"""The posted prices that recipes rest on, for deciding which to record (issue 612)."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.schemas.base import ApiModel, DecimalStr


class PostedProduct(ApiModel):
    """The product, with its pack: what the shelf price form needs to start from."""

    id: uuid.UUID
    name: str
    brand: str | None
    pack_qty: DecimalStr | None
    pack_unit: str | None
    pack_count: int | None
    piece_name: str | None


class PostedRecipe(ApiModel):
    id: uuid.UUID
    title: str


class PostedPriceUse(ApiModel):
    """A product whose posted price stands in for a real one in some recipe's cost."""

    product: PostedProduct
    ingredient_name: str
    price: DecimalStr
    qty: DecimalStr
    unit: str
    store_name: str
    observed_at: datetime
    stale: bool
    lines: int
    recipes: list[PostedRecipe]  # by title


class PostedPriceUses(ApiModel):
    """Most recipes first, then most lines, then by name."""

    items: list[PostedPriceUse]
