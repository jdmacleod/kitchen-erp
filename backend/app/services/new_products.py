"""What a new product starts with: its kind, and the produce defaults (03 §1H, issue 371).

Every create path comes here: the product form, a receipt line made into a product,
To identify's naming, and a clip or lookup accepted as a new product.

The kind, when the person chose none: a store's own brand (16, 2R) is private label,
a product sold only at one vendor is that vendor's, a brand or a barcode is branded,
and anything else is loose.

Produce (an ingredient whose category key is ``produce``, ``categories.is_produce``)
is usually sold loose, by the pound or the piece, and has no brand. Stores still put
one on it: their own name, a department header ("WET VEGETABLES - …") or a word like
"Organic". So for produce:

- a brand that is one of those is not kept, whoever gave it; a brand from a page or
  a helper is not kept either, only one the person typed;
- but a **packed** product ("5 lb bag", not priced per weight) keeps a page's brand,
  and a store's own name when the brand table lists it as a house brand (issue 694);
- and a person told that a brand will be dropped may keep it all the same;
- with no brand and no barcode the kind is ``random_weight`` when it is priced per
  weight, else ``loose``;
- a cultivar in the name ("Honeycrisp apples") is its ``variety`` (03, 1H amendment
  2026-10-27).

Meat and seafood with no brand and no barcode are weighed at a counter, so their kind
is ``random_weight``. For every food, the words' facts (``product_facts``: organic,
species, bone, lean ratio, ...) start the attributes; the person's own win.
- the name drops a leading "Fresh" and a trailing ", 1 ct" (``product_names``);
- "Organic" in the name or the brand ("Organic bananas", a store's organic line)
  marks the product organic in its attributes, even when the brand is dropped;
- with no pack given, a name that says "bunch" ("Cilantro bunch") makes the pack
  "1 bunch", unless it was priced per weight; and with a pack in bunches the name
  drops the word, since the pack says it (issue 371).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import categories, product_facts
from app.catalog import proposals as merging
from app.catalog.brand_names import is_never_brand, name_key
from app.catalog.product_names import drop_bunch, produce_name, says_bunch
from app.models import Ingredient, PurchaseLine
from app.models.geo import Vendor
from app.schemas.catalog import ProductCreate
from app.services import brands
from app.units.convert import BUNCH
from app.units.table import units_by_code

# A department or aisle header in capitals before a dash: "WET VEGETABLES - Herbs".
_DEPARTMENT = re.compile(r"^[A-Z][A-Z&/' ]*[A-Z]\s*[-–:]")
_UNITS = units_by_code()


@dataclass(frozen=True)
class Start:
    name: str
    brand: str | None
    kind: str
    pack_qty: Decimal | None = None
    pack_unit: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


def is_produce(ingredient: Ingredient) -> bool:
    return categories.is_produce(ingredient.category, ingredient.name)


async def store_names(db: AsyncSession) -> set[str]:
    """Every vendor's name, as brand keys: a store's name is never a produce brand."""
    return {name_key(n) for n in (await db.execute(select(Vendor.name))).scalars()}


def not_a_brand(brand: str, stores: set[str]) -> bool:
    """A store's name, a department header or a word that describes the food."""
    return is_never_brand(brand) or bool(_DEPARTMENT.match(brand)) or name_key(brand) in stores


# Why a produce brand is not kept: it describes the food or a department, it is a store's
# name, or a page put it on something sold loose.
Dropped = Literal["not_a_brand", "store_name", "loose"]


def is_packed(qty: Decimal | None, unit: str | None, *, per_weight: bool) -> bool:
    """Whether the pack is a fixed size: a weight, a volume or more than one piece, not
    priced per weight. One piece or a bunch is how loose produce is sold."""
    found = _UNITS.get(unit or "")
    if per_weight or found is None or qty is None or qty <= 0 or unit == BUNCH:
        return False
    return found.dimension in ("mass", "volume") or qty * found.to_base_factor > 1


def why_dropped(
    brand: str, stores: set[str], *, house: bool, packed: bool, typed: bool
) -> Dropped | None:
    """Why this brand is not kept on produce, or None when it is."""
    if name_key(brand) in stores and not is_never_brand(brand):
        return None if house and packed else "store_name"
    if not_a_brand(brand, stores):
        return "not_a_brand"
    return None if typed or packed else "loose"


async def dropped_brand(
    db: AsyncSession, ingredient: Ingredient, brand: str, *, packed: bool, typed: bool
) -> Dropped | None:
    """``why_dropped`` for a product of this ingredient: only produce loses a brand."""
    if not is_produce(ingredient):
        return None
    house = packed and await brands.is_house_brand(db, brand)
    return why_dropped(brand, await store_names(db), house=house, packed=packed, typed=typed)


async def kind_for(
    db: AsyncSession,
    brand: str | None,
    barcode: str | None,
    *,
    exclusive_vendor_id: uuid.UUID | None = None,
    produce: bool = False,
    per_weight: bool = False,
    by_weight: bool = False,
) -> str:
    """The kind a product starts with when the person chose none. ``by_weight``: a food
    sold by weight at a counter (meat, seafood), weighed whenever it has no brand."""
    if await brands.is_house_brand(db, brand):
        return "private_label"
    if exclusive_vendor_id is not None:
        return "unbranded_vendor"
    if (brand or "").strip() or barcode:
        return "branded"
    return "random_weight" if by_weight or (produce and per_weight) else "loose"


async def start(
    db: AsyncSession,
    ingredient: Ingredient,
    *,
    name: str,
    brand: str | None,
    kind: str | None,
    barcode: str | None = None,
    exclusive_vendor_id: uuid.UUID | None = None,
    per_weight: bool = False,
    pack: tuple[Decimal | None, str | None] = (None, None),
    typed: bool = True,
    keep_brand: bool = False,
) -> Start:
    """A new product's name, brand, kind and pack; the produce defaults when it is produce.
    ``typed``: a person gave the brand. ``keep_brand``: they keep one that would be dropped."""
    produce = is_produce(ingredient)
    category = categories.key(ingredient.category)
    pack_qty, pack_unit = pack
    # What the words say: organic, a cultivar, meat and seafood facts (03, 1H).
    attributes = product_facts.facts_for(category, name, ingredient.name, brand)
    if produce:
        name = produce_name(name)
        brand = (brand or "").strip() or None
        packed = is_packed(*pack, per_weight=per_weight)
        if brand and not keep_brand:
            dropped = await dropped_brand(db, ingredient, brand, packed=packed, typed=typed)
            brand = None if dropped else brand
        if pack_qty is None and not per_weight and says_bunch(name):
            pack_qty, pack_unit = Decimal(1), BUNCH
    if pack_unit == BUNCH:
        name = drop_bunch(name)
    kind = kind or await kind_for(
        db,
        brand,
        barcode,
        exclusive_vendor_id=exclusive_vendor_id,
        produce=produce,
        per_weight=per_weight,
        by_weight=category in ("meat", "seafood"),
    )
    return Start(name.strip(), brand, kind, pack_qty, pack_unit, attributes)


async def for_create(
    db: AsyncSession, ingredient: Ingredient, payload: ProductCreate, *, per_weight: bool
) -> Start:
    """How a product made from a ``ProductCreate`` starts: the form, a receipt line, naming."""
    return await start(
        db,
        ingredient,
        name=payload.name,
        brand=payload.brand,
        kind=payload.kind,
        barcode=payload.barcode,
        exclusive_vendor_id=payload.exclusive_vendor_id,
        per_weight=per_weight,
        pack=(payload.pack_qty, payload.pack_unit),
    )


async def lines_per_weight(db: AsyncSession, line_ids: list[uuid.UUID]) -> bool:
    """Whether a receipt line (any of them) was bought by weight: "0.82 lb @ 1.99 /lb"."""
    if not line_ids:
        return False
    units = await db.execute(select(PurchaseLine.unit).where(PurchaseLine.id.in_(line_ids)))
    return any(priced_per_weight({"unit": u}) for u in units.scalars())


def priced_per_weight(price: Mapping[str, Any] | None) -> bool:
    """Whether a posted price ({amount, qty, unit}) is for a weight: "0.69 / lb"."""
    unit = _UNITS.get(str((price or {}).get("unit") or ""))
    return unit is not None and unit.dimension == "mass"


def sold_by_weight(fields: dict[str, Any], price: Mapping[str, Any] | None) -> bool:
    """Whether a proposal's product is priced per weight, by its posted price, or else by
    what the page says: a price with no store to record it at, or an average weight."""
    if price is not None:
        return priced_per_weight(price)
    said = merging.price_basis(merging.value(fields, "price"))
    return priced_per_weight(said) or bool(merging.value(fields, "average_weight"))


async def check_brand(
    db: AsyncSession,
    ingredient: Ingredient,
    fields: dict[str, Any],
    price: Mapping[str, Any] | None,
) -> tuple[Dropped | None, str]:
    """What accepting would do with the brand, for review to say first: why it would be
    dropped, if it would, and the kind the product then starts with."""
    per_weight = sold_by_weight(fields, price)
    brand = str(merging.value(fields, "brand") or "").strip()
    dropped = None
    if brand:
        packed = is_packed(*pack_of(fields), per_weight=per_weight)
        dropped = await dropped_brand(db, ingredient, brand, packed=packed, typed=by_person(fields))
    kind = await kind_for(
        db,
        None if dropped else brand,
        merging.value(fields, "gtin"),
        produce=is_produce(ingredient),
        per_weight=per_weight,
        by_weight=categories.key(ingredient.category) in ("meat", "seafood"),
    )
    return dropped, kind


async def from_fields(
    db: AsyncSession,
    ingredient: Ingredient,
    fields: dict[str, Any],
    *,
    kind: str | None,
    price: Mapping[str, Any] | None,
    keep_brand: bool = False,
) -> tuple[Start, dict[str, Any]]:
    """A proposal accepted as a new product: how it starts, and the fields to apply.

    For loose produce, only a brand the person typed is kept (a page's or a helper's is
    the store's word, not a maker's), and the name loses its retail filler.
    """
    brand_state = fields.get("brand")
    brand = brand_state["value"] if brand_state else None
    begin = await start(
        db,
        ingredient,
        name=str(fields["title"]["value"]),
        brand=str(brand).strip() if brand else None,
        kind=kind,
        barcode=fields["gtin"]["value"] if fields.get("gtin") else None,
        per_weight=sold_by_weight(fields, price),
        pack=pack_of(fields),
        typed=by_person(fields),
        keep_brand=keep_brand,
    )
    settled = {**fields, "title": {**fields["title"], "value": begin.name}}
    if begin.brand is None:
        settled.pop("brand", None)
    if begin.pack_unit == BUNCH and not fields.get("pack"):
        # The title said "bunch", so the pack says it now, from the title's own source.
        settled["pack"] = {
            "value": {"qty": "1", "unit": BUNCH},
            "source": fields["title"]["source"],
            "alternatives": [],
            "conflict": False,
        }
    return begin, settled


def by_person(fields: dict[str, Any]) -> bool:
    return (fields.get("brand") or {}).get("source") == "person"


def pack_of(fields: dict[str, Any]) -> tuple[Decimal | None, str | None]:
    """A proposal's pack as (qty, unit), or (None, None) when it has none."""
    pack = merging.value(fields, "pack")
    try:
        return Decimal(str(pack["qty"])), str(pack["unit"])
    except (KeyError, TypeError, InvalidOperation):
        return None, None
