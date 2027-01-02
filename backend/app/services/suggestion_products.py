"""The products review's suggestions stand for, as they are now (04, 2D; #590).

A learned wording is stored under the till's words, so its suggestion carried those
words and a person had to guess the product. The product is read when the purchase
is, so a rename shows at once and drafts parsed earlier gain it too.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, PurchaseLine
from app.schemas.purchases import SuggestedProduct


def _asks(line: PurchaseLine) -> bool:
    """Whether review still offers anything for the line."""
    return line.product_id is None and bool(line.suggestions)


async def for_lines(db: AsyncSession, lines: list[PurchaseLine]) -> dict[uuid.UUID, dict[str, Any]]:
    """Every product offered on these lines, in one query, or none when none is."""
    ids = {
        uuid.UUID(s["product_id"])
        for line in lines
        if _asks(line)
        for s in line.suggestions
        if s.get("product_id")
    }
    if not ids:
        return {}
    # Only the columns shown: a whole product would load its codes too.
    columns = [getattr(Product, name) for name in SuggestedProduct.model_fields]
    rows = await db.execute(select(*columns).where(Product.id.in_(ids)))
    return {r.id: SuggestedProduct.model_validate(r).model_dump(mode="json") for r in rows}


def shown(line: PurchaseLine, products: dict[uuid.UUID, dict[str, Any]]) -> list[dict[str, Any]]:
    """The line's suggestions, each naming its product. What accepting does is offered
    once: two learned wordings of one product are one choice, the closer one. A product
    that is gone can't be accepted, so it isn't offered."""
    if not _asks(line):
        return line.suggestions or []
    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for suggestion in line.suggestions:
        pid = suggestion.get("product_id")
        does = (pid, bool(suggestion.get("ignore")), suggestion.get("supply_category"))
        product = products.get(uuid.UUID(pid)) if pid else None
        if does in seen or (pid and product is None):
            continue
        seen.add(does)
        out.append({**suggestion, "product": product} if product else suggestion)
    return out
