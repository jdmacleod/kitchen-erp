"""The sizes and bundles one maker's page sells (04, 2M; #683). Pure: no I/O.

A shop's page often lists several: schema.org's ``ProductGroup`` with ``hasVariant``, or
products that say ``isVariantOf``. Each has its own size, barcode, item number and price,
so none of them counts until a person says which one they buy, and then only that one's
do. A bundle also needs how many it holds: "2 jars" is never one jar.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlsplit

from app.catalog import extract as ladder
from app.catalog.proposals import Candidate

MAX_SIZES = 50
# What a page says of one size only, and its address, which each size has of its own.
SIZED = frozenset(
    {"pack", "pieces", "gtin", "item_number", "price", "average_weight", "on_sale", "url"}
)
OTHER = "other"  # the person buys none of those listed

_HOLDERS = (
    r"(?:packs?|pk|jars?|bottles?|cans?|bags?|box(?:es)?|tins?|pouch(?:es)?|cartons?|tubs?"
    r"|tubes?|packets?|packages?|units?)"
)
_MANY = re.compile(
    rf"(?<![\d.])(\d{{1,3}})\s{{0,2}}-?\s{{0,2}}{_HOLDERS}\b"
    r"|\b(?:pack|case|set|box|bundle|carton)\s{1,2}of\s{1,2}(\d{1,3})\b",
    re.IGNORECASE,
)
_BUNDLE = re.compile(r"\b(?:bundle|case|multi-?pack|variety pack|twin pack)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Size:
    """One size as the page lists it. For a bundle, ``pack`` is what each one in it holds,
    when that is known, and ``count`` how many the page seems to say there are."""

    key: str
    name: str
    pack: dict[str, str] | None = None
    pieces: dict[str, str] | None = None
    gtin: str | None = None
    item_number: str | None = None
    price: Any = None
    url: str | None = None
    bundle: bool = False
    count: int | None = None
    # The page says what each one holds ("2 x 24 oz"), so there is nothing to work out.
    stated: bool = False
    # The page's own address names this one.
    here: bool = False


def _ref(node: Any) -> str | None:
    value = node.get("@id") if isinstance(node, Mapping) else None
    return value if isinstance(value, str) else None


def _listed(blocks: list[str]) -> list[Mapping[str, Any]]:
    """The page's sizes, or the one product it is about."""
    nodes: list[Mapping[str, Any]] = []
    for raw in blocks:
        try:
            nodes.extend(ladder._nodes(json.loads(raw, parse_float=Decimal)))
        except (ValueError, RecursionError):
            continue
    by_id = {ref: n for n in nodes if (ref := _ref(n)) and len(n) > 1}

    def variants() -> Iterator[Mapping[str, Any]]:
        for node in nodes:
            inside = node.get("hasVariant")
            for item in inside if isinstance(inside, list) else [inside]:
                if isinstance(item, Mapping):
                    yield by_id.get(_ref(item) or "", item) if len(item) == 1 else item
            if "Product" in ladder._types(node) and node.get("isVariantOf"):
                yield node

    if found := list(variants()):
        return found
    products = [n for n in nodes if "Product" in ladder._types(n)]
    return products if len(products) == 1 else []


def _url(node: Mapping[str, Any], page_url: str) -> str | None:
    """The size's own address, when it is on the page's site."""
    offers = node.get("offers")
    first = offers[0] if isinstance(offers, list) and offers else offers
    for holder in (node, first):
        value = holder.get("url") if isinstance(holder, Mapping) else None
        if not isinstance(value, str) or len(value) > 1000:
            continue
        try:
            full = urlsplit(urljoin(page_url, value.strip()))
            same = full.hostname == urlsplit(page_url).hostname
        except ValueError:
            continue
        if full.scheme in ("http", "https") and same:
            path = full.path if full.query else full.path.rstrip("/")
            return full._replace(path=path, netloc=full.netloc.lower(), fragment="").geturl()
    return None


def _size(node: Mapping[str, Any], page_url: str) -> Size | None:
    name, size = ladder._text(node.get("name")), node.get("size")
    if isinstance(size, Mapping):
        size = f"{size.get('value') or ''} {size.get('unitText') or size.get('unitCode') or ''}"
    texts = [t for t in (ladder._text(size), name) if t]
    if not texts:
        return None
    # A shop's "weight" is often the parcel's, so only the size and the name are read.
    pack = pieces = None
    bundle, count = False, None
    for text in texts:
        if found := _MANY.search(text):
            count = count or int(found.group(1) or found.group(2))
            bundle = bundle or count > 1
        bundle = bundle or bool(_BUNDLE.search(text))
    # "6 x 330 ml": six of 330 ml, wherever it is said.
    multi = next((m for t in texts if (m := ladder._MULTIPACK.search(t))), None)
    if multi:
        bundle, count = True, int(multi.group(1))
    each = [f"{multi.group(2)} {multi.group(3)}"] if multi else []
    for text in each or texts:
        pack, pieces = ladder.size_from_text(_MANY.sub(" ", text) if bundle else text)
        if pack:
            break
    gtins = ("gtin14", "gtin13", "gtin12", "gtin8", "gtin")
    gtin = next((g for k in gtins if (g := ladder._gtin(node.get(k)))), None)
    skus = ("sku", "productID", "mpn")
    sku = next((s for k in skus if (s := ladder._text(node.get(k)))), None)
    slug = re.sub(r"[^a-z0-9]+", "-", " ".join(reversed(texts)).lower()).strip("-")
    return Size(
        key=(gtin or sku or slug or "size")[:64],
        name=name or texts[0],
        pack=pack,
        pieces=None if bundle else pieces,
        gtin=gtin,
        item_number=sku,
        price=ladder._offer(node.get("offers")),
        url=_url(node, page_url),
        bundle=bundle,
        count=count if bundle and count else None,
        stated=multi is not None and pack is not None,
    )


def _times(pack: Mapping[str, str], count: int) -> dict[str, str]:
    return {"qty": format(Decimal(pack["qty"]) * count, "f"), "unit": pack["unit"]}


def _each(size: Size, singles: list[dict[str, str]]) -> Size:
    """What each one in a bundle holds. A page may print the bundle's total instead, or
    leave it out: the one single size it sells then says."""
    if not size.bundle or size.stated or len(singles) != 1:
        return size
    single = singles[0]
    if size.pack is None:
        return replace(size, pack=single)
    total = _times(single, size.count or 1)
    same = total["unit"] == size.pack["unit"] and Decimal(total["qty"]) == Decimal(size.pack["qty"])
    return replace(size, pack=single) if same else size


def _named_by(page_url: str, sizes: list[Size]) -> int | None:
    """The one size the page's address names: by an address of its own, or its number."""
    page = urlsplit(page_url)
    query = set(parse_qsl(page.query))

    def names(size: Size) -> bool:
        if size.item_number and size.item_number in {v for _, v in query}:
            return True
        own = urlsplit(size.url or "")
        wanted = set(parse_qsl(own.query))
        if own.path.rstrip("/") != page.path.rstrip("/"):
            return False
        return wanted <= query and (bool(wanted) or len({s.url for s in sizes}) == len(sizes))

    found = [i for i, size in enumerate(sizes) if names(size)]
    return found[0] if len(found) == 1 else None


def read(page_url: str, blocks: list[str], site_names: set[str]) -> list[Size]:
    """Every size the page lists, the one its address names first. Empty for a page about
    one plain product, which the ordinary extraction reads."""
    out: list[Size] = []
    seen: set[tuple[Any, ...]] = set()
    listed = _listed(blocks)
    for node in listed[: MAX_SIZES * 2]:
        size = _size(node, page_url)
        if size is None:
            continue
        mark = (size.name, str(size.pack), size.gtin, size.item_number, size.url)
        if mark in seen:
            continue
        seen.add(mark)
        used = {s.key for s in out} | {OTHER}
        key, n = size.key, 2
        while key in used:
            key, n = f"{size.key[:60]}-{n}", n + 1
        out.append(replace(size, key=key, name=ladder.clean_title(size.name, site_names)))
    out = out[:MAX_SIZES]
    grouped = any("hasVariant" in b or "isVariantOf" in b for b in blocks)
    if not grouped and not any(s.bundle for s in out):
        return []
    singles: list[dict[str, str]] = []
    for s in out:
        if not s.bundle and s.pack and s.pack not in singles:
            singles.append(s.pack)
    out = [_each(s, singles) for s in out]
    if len(out) > 1 and (at := _named_by(page_url, out)) is not None:
        out = [replace(out[at], here=True), *out[:at], *out[at + 1 :]]
    return out


def asks(sizes: list[Size]) -> bool:
    """Whether a person has to say which one they buy, or how many a bundle holds."""
    return len(sizes) > 1 or any(s.bundle for s in sizes)


def settled(sizes: list[Size]) -> Size | None:
    """The size that needs no question: the only one, or the one the address names. A
    bundle always asks how many."""
    if not sizes or sizes[0].bundle:
        return None
    return sizes[0] if len(sizes) == 1 or sizes[0].here else None


def address(size: Size | None, sizes: list[Size], canonical: str) -> str:
    """Each size's page is its own, so that clipping it again finds its product."""
    if size is None or not asks(sizes) or len(sizes) == 1:
        return canonical
    own = [s.url for s in sizes].count(size.url) == 1
    return size.url if size.url and own else f"{canonical}#{size.key}"


def _without_size(name: str) -> str:
    for pattern in (ladder._MULTIPACK, ladder._PACK, ladder._PIECES, _MANY, _BUNDLE):
        name = pattern.sub(" ", name)
    return re.sub(r"[^a-z]", "", name.lower())


def _own_name(sizes: list[Size]) -> bool:
    """Whether the sizes differ in more than size: a flavour, say."""
    return len({_without_size(s.name) for s in sizes}) > 1


def only_of(
    size: Size | None,
    count: int | None,
    sizes: list[Size],
    candidates: list[Candidate],
    canonical: str,
) -> list[Candidate]:
    """What was read of the page, less what belongs to one size, and with what belongs to
    the size chosen. Nothing of the others is left, their names included."""
    names = {s.name for s in sizes}
    if asks(sizes):
        candidates = [
            c
            for c in candidates
            if c.field not in SIZED
            and (c.field != "title" or c.source == "person" or c.value not in names)
        ]
    found: list[tuple[str, Any]] = [("url", address(size, sizes, canonical))]
    titled = any(c.field == "title" for c in candidates)
    if sizes and (not titled or (size is not None and _own_name(sizes))):
        found.append(("title", (size or sizes[0]).name))
    if size is not None:
        pack, pieces = size.pack, size.pieces
        if size.bundle and count:
            # Two jars of 16 oz are 32 oz in 2 pieces; of an unknown size, 2 each.
            held = pack is not None and pack["unit"] != "each" and count > 1
            pieces = {"count": str(count)} if held else None
            pack = _times(pack or {"qty": "1", "unit": "each"}, count)
        found += [("pack", pack), ("pieces", pieces), ("gtin", size.gtin)]
        found += [("item_number", size.item_number), ("price", size.price)]
    return [*(Candidate(f, v, "page_data") for f, v in found if v is not None), *candidates]
