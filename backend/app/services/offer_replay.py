"""How often the product a person chose was already on offer (04, 2D and 2I; #590).

Each wording a person has answered at a vendor is one case, asked again as of the
moment it was first answered: with the products, learned wording and prices recorded
by then. Review's offers and To identify's are each counted. Reads only, and returns
counts only, so the numbers can be shared where the wording can't.

Three things are read as they are now, because no record says how they were: the
ingredient names and spellings, the brands, and where an answer has changed since, the
product it names today. The language model's pick is not replayed: review's offers are
the ones it shows without a model.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.line_words import align
from app.models import Product, Purchase, PurchaseLine, ReceiptAlias
from app.models.geo import VendorLocation
from app.services import brands, catalog, naming_candidates, naming_words
from app.services.naming import read_pack
from app.services.resolution import fuzzy_aliases, shortlist_suggestions

# A product younger than this when its wording was answered was made for the answer.
MADE_FOR_IT = timedelta(minutes=1)
SHOWN = 3


@dataclass
class Tally:
    """One page's offers over the cases whose product existed."""

    first: int = 0
    top: int = 0
    nothing: int = 0

    def add(self, offered: Sequence[uuid.UUID], chosen: uuid.UUID) -> None:
        self.first += offered[:1] == [chosen]
        self.top += chosen in offered[:SHOWN]
        self.nothing += not offered


@dataclass
class Replay:
    # Wording a person matched to a product, and how much of it made that product.
    answered: int = 0
    made_new: int = 0
    # The rest: the product was in the catalog, so either page could have offered it.
    existing: int = 0
    pages: dict[str, Tally] = field(
        default_factory=lambda: {"review": Tally(), "to_identify": Tally()}
    )


async def _cases(db: AsyncSession) -> list[tuple[ReceiptAlias, Product, PurchaseLine]]:
    """Each wording answered with a product, with the first line a person matched by it."""
    rows = await db.execute(
        select(ReceiptAlias, Product, PurchaseLine)
        .join(Product, Product.id == ReceiptAlias.product_id)
        .join(VendorLocation, VendorLocation.vendor_id == ReceiptAlias.vendor_id)
        .join(Purchase, Purchase.vendor_location_id == VendorLocation.id)
        .join(PurchaseLine, PurchaseLine.purchase_id == Purchase.id)
        .where(
            ReceiptAlias.confirmed_count >= 1,
            PurchaseLine.raw_text_norm == ReceiptAlias.raw_text_norm,
            PurchaseLine.product_id == ReceiptAlias.product_id,
            PurchaseLine.resolved_by.is_not(None),
            PurchaseLine.removed_at.is_(None),
            Purchase.status != "voided",
        )
        .distinct(ReceiptAlias.created_at, ReceiptAlias.id)
        .order_by(ReceiptAlias.created_at, ReceiptAlias.id, Purchase.purchased_at, PurchaseLine.seq)
    )
    return [(a, p, ln) for a, p, ln in rows.unique().all()]


class _Words:
    """The abbreviations learned so far, replayed from the wording answered so far, in
    the shape ``line_words.expansions`` gives: a vendor's own first, else anyone's."""

    def __init__(self) -> None:
        self.own: dict[uuid.UUID, dict[str, Counter[str]]] = defaultdict(dict)
        self.anywhere: dict[str, Counter[str]] = {}

    def learn(self, vendor_id: uuid.UUID, norm: str, name: str) -> None:
        for word, expansion in align(norm, name):
            self.own[vendor_id].setdefault(word, Counter())[expansion] += 1
            self.anywhere.setdefault(word, Counter())[expansion] += 1

    def at(self, vendor_id: uuid.UUID) -> dict[str, list[tuple[str, int]]]:
        return {
            word: sorted(counts.items(), key=lambda e: (-e[1], e[0]))
            for word, counts in (self.anywhere | self.own[vendor_id]).items()
        }


def _distinct(ids: list[str | None]) -> list[uuid.UUID]:
    return [uuid.UUID(i) for i in dict.fromkeys(ids) if i]


async def _review(db: AsyncSession, alias: ReceiptAlias, line: PurchaseLine) -> list[uuid.UUID]:
    """The products review offers, in order: similar learned wording, else similar names."""
    norm, before = alias.raw_text_norm, alias.created_at
    offers = await fuzzy_aliases(db, alias.vendor_id, norm, before)
    if not offers:
        offers = await shortlist_suggestions(
            db, norm, alias.vendor_id, {}, line=line, use_model=False, before=before
        )
    return _distinct([o["product_id"] for o in offers])


async def _to_identify(
    db: AsyncSession,
    alias: ReceiptAlias,
    known: naming_words.NamingWords,
    index: catalog.IngredientIndex,
    products: dict[uuid.UUID, list[Product]],
) -> list[uuid.UUID]:
    """To identify's "Maybe one you have": products of the ingredient the wording names."""
    _, words = read_pack(alias.raw_text_norm.split())
    named = await naming_words.suggest(db, known, alias.vendor_id, words)
    match = next(
        iter(await catalog.ingredients_in_text(db, alias.raw_text_norm, limit=1, index=index)),
        None,
    )
    if match is None or match.id is None:
        return []
    had = [p for p in products.get(match.id, []) if p.created_at < alias.created_at]
    family = (await brands.families_of(db, {named.brand})) if named.brand else {}
    ranked = naming_candidates.rank(named.name, had, named.brand, family.get(named.brand or ""))
    return [p.id for p in ranked]


async def replay(db: AsyncSession) -> Replay:
    index = await catalog.ingredient_index(db)
    known = await naming_words.load(db)
    products = await naming_candidates.by_ingredient(db, set(index.by_id))
    learned = _Words()
    out = Replay()
    for alias, product, line in await _cases(db):
        out.answered += 1
        if product.created_at > alias.created_at - MADE_FOR_IT:
            out.made_new += 1
        else:
            out.existing += 1
            known.learned[alias.vendor_id] = learned.at(alias.vendor_id)
            found = {
                "review": await _review(db, alias, line),
                "to_identify": await _to_identify(db, alias, known, index, products),
            }
            for page, offered in found.items():
                out.pages[page].add(offered, product.id)
        learned.learn(alias.vendor_id, alias.raw_text_norm, product.name)
    return out
