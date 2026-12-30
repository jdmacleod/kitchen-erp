"""Barcodes printed in receipt lines, offered for the product a line is (04, 2K; #456).

Some tills print each item's barcode inside its text. A line that prints exactly one
offers it: to remember for the product chosen, or to start a new product with. Only a
person's click records it. In-store numbers are not barcodes of a product, and one that
another product already holds is never offered.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import receipt_codes
from app.catalog.identifiers import display
from app.core.errors import ApiError
from app.models import Product, ProductIdentifier, Purchase, PurchaseLine
from app.services.purchases import get_purchase

# What fills a product's barcode field (Product.barcode_identifier).
_BARCODE_SCHEMES = ("gtin", "other")


@dataclass(frozen=True)
class LineBarcode:
    """A line's barcode as shown, and whether its product may be asked to remember it."""

    barcode: str
    offered: bool


def _printed(printed_text: str | None, raw_text: str | None) -> str | None:
    """The one barcode the line prints, as a GTIN-14; raw_text may lack it (2S)."""
    return receipt_codes.product_barcode(printed_text or raw_text or "")


async def _owners(db: AsyncSession, gtins: Iterable[str]) -> dict[str, uuid.UUID]:
    """The product holding each barcode, active or not."""
    wanted = set(gtins)
    if not wanted:
        return {}
    rows = await db.execute(
        select(ProductIdentifier.value, ProductIdentifier.product_id).where(
            ProductIdentifier.scheme == "gtin", ProductIdentifier.value.in_(wanted)
        )
    )
    return {row.value: row.product_id for row in rows}


async def _with_barcode(db: AsyncSession, product_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Which of the products already have a barcode."""
    wanted = set(product_ids)
    if not wanted:
        return set()
    rows = await db.scalars(
        select(ProductIdentifier.product_id).where(
            ProductIdentifier.product_id.in_(wanted),
            ProductIdentifier.scheme.in_(_BARCODE_SCHEMES),
        )
    )
    return set(rows)


async def for_purchase(db: AsyncSession, purchase: Purchase) -> dict[uuid.UUID, LineBarcode]:
    """Per item line, the barcode it prints that no product holds yet."""
    found = {
        line.id: (gtin, line.product_id)
        for line in purchase.lines
        if line.line_kind == "item" and (gtin := _printed(line.printed_text, line.raw_text))
    }
    held = await _owners(db, (gtin for gtin, _ in found.values()))
    has_one = await _with_barcode(db, (p for _, p in found.values() if p is not None))
    return {
        line_id: LineBarcode(display("gtin", gtin), product is not None and product not in has_one)
        for line_id, (gtin, product) in found.items()
        if gtin not in held
    }


async def _of_lines(
    db: AsyncSession, line_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, frozenset[str]]:
    """Per line that prints any, all its barcodes: a line with two makes its group
    ambiguous, so it must not be dropped here."""
    wanted = set(line_ids)
    if not wanted:
        return {}
    rows = await db.execute(
        select(PurchaseLine.id, PurchaseLine.printed_text, PurchaseLine.raw_text).where(
            PurchaseLine.id.in_(wanted)
        )
    )
    return {
        i: found
        for i, printed, raw in rows
        if (found := receipt_codes.product_barcodes(printed or raw or ""))
    }


async def for_groups(db: AsyncSession, groups: list[Mapping[str, Any]]) -> list[str | None]:
    """Per to-identify group, in order, the barcode its lines print. Lines that read alike
    but print different barcodes are different items, so such a group offers none; nor
    does one with a line that prints two."""
    ids = [[uuid.UUID(str(line["line_id"])) for line in g["lines"]] for g in groups]
    printed = await _of_lines(db, (i for group in ids for i in group))
    held = await _owners(db, (g for found in printed.values() for g in found))
    out: list[str | None] = []
    for group in ids:
        codes = {gtin for i in group for gtin in printed.get(i, ())}
        gtin = codes.pop() if len(codes) == 1 else None
        out.append(display("gtin", gtin) if gtin and gtin not in held else None)
    return out


async def queue_offer(
    db: AsyncSession, product_id: uuid.UUID, line_ids: list[uuid.UUID]
) -> dict[str, Any] | None:
    """What to ask once these waiting lines are identified as the product: the line and
    the barcode to remember, or None when there is nothing to ask."""
    printed = await _of_lines(db, line_ids)
    gtins = {gtin for found in printed.values() for gtin in found}
    if len(gtins) != 1 or await _with_barcode(db, [product_id]) or await _owners(db, gtins):
        return None
    line_id, gtin = next(iter(printed)), next(iter(gtins))
    line = await db.get(PurchaseLine, line_id)
    if line is None:
        return None
    return {
        "purchase_id": line.purchase_id,
        "line_id": line_id,
        "barcode": display("gtin", gtin),
    }


async def remember(
    db: AsyncSession, purchase_id: uuid.UUID, line_id: uuid.UUID
) -> tuple[uuid.UUID, str]:
    """Record the line's barcode for its product; only on a person's click. Returns the
    product and the barcode as shown."""
    purchase = await get_purchase(db, purchase_id, lock=True)
    line = next((x for x in purchase.lines if x.id == line_id), None)
    if line is None:
        raise ApiError(404, "not_found", "No such line on this purchase.")
    gtin = _printed(line.printed_text, line.raw_text) if line.line_kind == "item" else None
    if gtin is None or line.product_id is None:
        raise ApiError(409, "no_barcode", "This line has no barcode to remember for its product.")
    product_id = line.product_id
    # Two people may answer for the same product at once from different purchases: the
    # second waits here, then finds the barcode the first saved.
    await db.execute(select(Product.id).where(Product.id == product_id).with_for_update())
    owner = (await _owners(db, [gtin])).get(gtin)
    if owner is not None and owner != product_id:
        other = await db.get(Product, owner)
        name = other.name if other else None
        raise ApiError(
            409,
            "identifier_taken",
            f"{name or 'Another product'} already has that barcode.",
            {"product_id": str(owner), "name": name},
        )
    if owner is None:
        if await _with_barcode(db, [product_id]):
            raise ApiError(409, "has_barcode", "This product already has a barcode.")
        db.add(
            ProductIdentifier(product_id=product_id, scheme="gtin", value=gtin, source="receipt")
        )
        try:
            await db.commit()
        except IntegrityError as exc:  # another product was given it meanwhile
            await db.rollback()
            raise ApiError(
                409, "identifier_taken", "Another product already has that barcode."
            ) from exc
    return product_id, display("gtin", gtin)
