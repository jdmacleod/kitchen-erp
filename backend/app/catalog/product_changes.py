"""Whether what a lookup found says anything new about a product (04, 2N; #588).

Pure: no database, no I/O. One rule decides both whether an answer opens a Product
update and what its review lists under "What's new", so an update never opens with
nothing to show. A value is news when Accept could write it and it names something
other than what the product holds:

- a pack within 5% of the product's is its pack: 6.8 kg on a 15 lb bag;
- "1 each" says less than a weight, a volume or a bunch, so it changes nothing;
- "64 oz" on a 64 fl oz bottle is loose wording for the same size;
- a brand is one brand in any spelling with the same key or the same brand row;
- a word that only describes food, or the store's own name on loose produce, is no brand.

The name is never news: the household's name for a product stands.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from app.catalog.brand_names import is_never_brand, name_key
from app.catalog.proposals import candidates_of, packs_disagree, value
from app.units.table import units_by_code

_UNITS = units_by_code()

# The fields that can be news, in the order review lists them.
FIELDS = ("brand", "pack", "pieces", "gtin")
# Kinds whose page may give the store's name as the brand.
LOOSE_KINDS = frozenset({"loose", "random_weight", "unbranded_vendor"})

Fields = Mapping[str, Mapping[str, Any]]
BrandIds = Mapping[str, Any]


@dataclass(frozen=True)
class Held:
    """What the product has now."""

    kind: str
    brand: str | None = None
    brand_id: Any = None
    pack: Mapping[str, Any] | None = None
    pack_count: int | None = None
    gtins: Collection[str] = ()
    # The names of the stores that list it, as brand name keys.
    store_keys: Collection[str] = field(default_factory=frozenset)


def _dimension(pack: Any) -> str | None:
    unit = _UNITS.get(str(pack.get("unit"))) if isinstance(pack, Mapping) else None
    return unit.dimension if unit else None


def _qty(pack: Mapping[str, Any]) -> Decimal | None:
    try:
        return Decimal(str(pack["qty"]))
    except (KeyError, InvalidOperation):
        return None


def adds_no_size(held: Any, found: Any) -> bool:
    """Whether a found pack names the held pack's size, or says less than it does."""
    if not packs_disagree(held, found):
        return True
    if _dimension(held) is None or _dimension(found) is None:
        return False
    qty = _qty(found)
    if found["unit"] == "each" and qty == 1:
        return _dimension(held) != "count"
    return held["unit"] == "fl_oz" and found["unit"] == "oz" and qty == _qty(held)


def same_brand(a: str, b: str, brand_ids: BrandIds) -> bool:
    if name_key(a) == name_key(b):
        return True
    known = brand_ids.get(a)
    return known is not None and known == brand_ids.get(b)


def _brand_is_news(held: Held, found: str, brand_ids: BrandIds) -> bool:
    if not name_key(found) or is_never_brand(found):
        return False
    if not held.brand:
        return not (held.kind in LOOSE_KINDS and name_key(found) in held.store_keys)
    if held.brand_id is not None and brand_ids.get(found) == held.brand_id:
        return False
    return not same_brand(held.brand, found, brand_ids)


def _pieces_are_news(held: Held, found: Mapping[str, Any], pack: Any) -> bool:
    # Pieces go only with a weight or a volume; a count pack already says how many.
    if _dimension(held.pack or pack) not in ("mass", "volume"):
        return False
    return str(held.pack_count or "") != str(found["count"])


def whats_new(held: Held, fields: Fields, brand_ids: BrandIds) -> dict[str, Any]:
    """The merged fields that say something the product doesn't have, by field."""
    out: dict[str, Any] = {}
    brand, pack = value(fields, "brand"), value(fields, "pack")
    pieces, gtin = value(fields, "pieces"), value(fields, "gtin")
    if brand and _brand_is_news(held, str(brand), brand_ids):
        out["brand"] = brand
    if pack and (held.pack is None or not adds_no_size(held.pack, pack)):
        out["pack"] = pack
    if pieces and _pieces_are_news(held, pieces, pack):
        out["pieces"] = pieces
    if gtin and gtin not in held.gtins:
        out["gtin"] = gtin
    return out


def _same_value(name: str, a: Any, b: Any, brand_ids: BrandIds) -> bool:
    if name == "brand":
        return same_brand(str(a), str(b), brand_ids)
    if name == "pack":
        return not packs_disagree(a, b)
    if name == "pieces":
        return a["count"] == b["count"]
    return a == b


def not_yet_asked(
    news: Mapping[str, Any], earlier: Iterable[Fields], brand_ids: BrandIds
) -> dict[str, Any]:
    """The news no earlier update already put to a person, as its choice or as an
    alternative beside it. A different value for the same field is still news."""
    asked = [(c.field, c.value) for fields in earlier for c in candidates_of(fields)]
    return {
        name: found
        for name, found in news.items()
        if not any(f == name and _same_value(name, v, found, brand_ids) for f, v in asked)
    }
