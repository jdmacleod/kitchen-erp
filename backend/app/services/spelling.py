"""A likely spelling for a word OCR misread on a receipt line (2S, U9).

OCR turns one letter into another (FRESNO into FRESMO, OREGANO into OREGAND).
A word on an item line that the catalog does not know, and that is one edit
from exactly one word it does know, is offered as "maybe FRESNO". Only a
suggestion: a person's tap changes the line's text, and the printed row stays.
"""

from __future__ import annotations

import re
import string
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import ColumnElement, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Ingredient, IngredientAlias, Product
from app.models.base import Timestamped

# Shorter words are mostly abbreviations ("BBY", "ORG"), where one edit finds
# a different word as often as the right one.
_MIN_LEN = 5
_WORD = re.compile(r"[A-Za-z]+")
_LETTERS = string.ascii_lowercase

# Words a till prints about prices and payment, which a line's text can carry
# with its item ("Regular Price 2.10, You saved 0.60"). They are not food, so the
# catalog never has them and a food one edit away ("prime", "shaved") would be
# offered for them.
RECEIPT_WORDS = frozenset(
    {
        "balance",
        "bonus",
        "change",
        "coupon",
        "credit",
        "deposit",
        "discount",
        "items",
        "manual",
        "member",
        "points",
        "price",
        "promo",
        "quantity",
        "redemption",
        "regular",
        "reward",
        "saved",
        "saving",
        "subtotal",
        "total",
        "weight",
    }
)


def words(texts: Iterable[str | None]) -> frozenset[str]:
    """Every word of the texts, casefolded, long enough to correct towards."""
    return frozenset(
        w.casefold() for text in texts if text for w in _WORD.findall(text) if len(w) >= _MIN_LEN
    )


def _one_edit(word: str) -> set[str]:
    """Every string one substitution, insertion or deletion away from ``word``."""
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    out = {a + b[1:] for a, b in splits if b}
    out |= {a + c + b[1:] for a, b in splits if b for c in _LETTERS if c != b[0]}
    out |= {a + c + b for a, b in splits for c in _LETTERS}
    return out


def _cased(maybe: str, like: str) -> str:
    return maybe.upper() if like.isupper() else maybe


def _known(key: str, vocabulary: frozenset[str]) -> bool:
    """A word the catalog has, or has in the singular or plural ("peppers", "pepper")."""
    forms = {key, key + "s", key + "es"}
    forms |= {key[:-1]} if key.endswith("s") else set()
    forms |= {key[:-2]} if key.endswith("es") else set()
    return bool(forms & vocabulary)


def suggest(text: str | None, vocabulary: frozenset[str]) -> list[dict[str, str]]:
    """The words of ``text`` with one likely spelling each, as {word, maybe}."""
    out: list[dict[str, str]] = []
    for word in _WORD.findall(text or ""):
        key = word.casefold()
        if len(key) < _MIN_LEN or _known(key, vocabulary) or _known(key, RECEIPT_WORDS):
            continue
        near = _one_edit(key) & vocabulary
        if len(near) == 1:
            out.append({"word": word, "maybe": _cased(near.pop(), word)})
    return out


def known_by(model: type[Timestamped], before: datetime | None) -> ColumnElement[bool]:
    """What was recorded by then, for ``offer_replay``; everything when no time is given."""
    return true() if before is None else model.created_at < before


async def vocabulary(db: AsyncSession, before: datetime | None = None) -> frozenset[str]:
    """The catalog's words: ingredient names and aliases, product names and brands."""
    ingredients, products = known_by(Ingredient, before), known_by(Product, before)
    rows = [
        *(await db.scalars(select(Ingredient.name).where(ingredients))),
        *(
            await db.scalars(
                select(IngredientAlias.name_norm).where(known_by(IngredientAlias, before))
            )
        ),
        *(await db.scalars(select(Product.name).where(products))),
        *(await db.scalars(select(Product.brand).where(products))),
    ]
    return words(rows)
