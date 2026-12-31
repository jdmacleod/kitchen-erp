"""The naming pass's suggested name, word by word (04, 2I; #384).

Each waiting row's printed words (pack size removed) are shown through what the
household already knows: this vendor's learned abbreviations (#388), a one-edit
spelling fix for an OCR misread, and the one catalog or standard-list word an
abbreviation can stand for. Every change is returned with the printed word, so
the page can show it and a person can undo it. Computed per request, never stored.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import standard
from app.catalog.line_words import Vocabulary, WordChange, suggest_words, unread
from app.models import Ingredient, IngredientAlias, Product
from app.services import line_words, naming_brands, spelling

# A store's one-letter department mark on the first word ("Q-FENNEL", "Q-PARSNIPS"):
# shown without it when the rest is a word the household knows, as a change the
# person can undo, so "T-BONE" stays unless "bone" alone reads better to them.
_STORE_PREFIX = re.compile(r"[A-Z]-([A-Z]{3,})")
# Flags some tills print after the name ("OATS NP"), never a word of it.
_TRAILING_FLAGS = frozenset({"NP"})


def sentence(words: list[str]) -> str:
    """Sentence case: "rvrbnd bread flr" → "Rvrbnd bread flr"."""
    text = " ".join(words).lower()
    return text[:1].upper() + text[1:]


@dataclass
class NamingWords:
    """What one request's rows are named with, loaded once (#183)."""

    vocabulary: Vocabulary
    spelling: frozenset[str]
    brands: dict[str, str]
    learned: dict[uuid.UUID, dict[str, list[tuple[str, int]]]] = field(default_factory=dict)


async def load(db: AsyncSession, before: datetime | None = None) -> NamingWords:
    """``before`` leaves out names recorded since, for ``offer_replay``."""
    by_then = spelling.known_by
    entries = standard.by_key().values()
    texts = [
        *(
            await db.scalars(
                select(Ingredient.name).where(Ingredient.active, by_then(Ingredient, before))
            )
        ),
        *(
            await db.scalars(
                select(IngredientAlias.name_norm).where(by_then(IngredientAlias, before))
            )
        ),
        *(await db.scalars(select(Product.name).where(Product.active, by_then(Product, before)))),
        *(e.name for e in entries),
        *(s for e in entries for s in e.spellings),
    ]
    return NamingWords(
        Vocabulary.of(texts), await spelling.vocabulary(db, before), await naming_brands.by_key(db)
    )


@dataclass(frozen=True)
class Suggested:
    """A row's suggested name and brand, from its printed words."""

    name: str
    # The printed words the name is built from (the brand's taken off), and each
    # one it shows differently, indexed within them.
    words: list[str]
    changes: list[WordChange]
    # Words still shown as printed without being known (#389).
    unread: int
    brand: str | None


async def suggest(
    db: AsyncSession, known: NamingWords, vendor_id: uuid.UUID, words: list[str]
) -> Suggested:
    """The suggested name and brand for these printed words (#384, #390)."""
    while len(words) > 1 and words[-1] in _TRAILING_FLAGS:
        words = words[:-1]
    if vendor_id not in known.learned:
        found = await line_words.expansions(db, vendor_id)
        known.learned[vendor_id] = {
            w: [(e.expansion, e.count) for e in exps] for w, exps in found.items()
        }
    spelled = {
        s["word"].casefold(): s["maybe"] for s in spelling.suggest(" ".join(words), known.spelling)
    }
    changes = suggest_words(
        words, learned=known.learned[vendor_id], spelled=spelled, vocabulary=known.vocabulary
    )
    prefixed = _STORE_PREFIX.fullmatch(words[0]) if words else None
    bare = prefixed.group(1).lower() if prefixed else ""
    if bare and known.vocabulary.knows(bare) and all(c.index != 0 for c in changes):
        changes = [WordChange(0, words[0], bare, "store_prefix"), *changes]
    shown = [w.lower() for w in words]
    for change in changes:
        shown[change.index] = change.shown
    # A leading brand becomes the Brand, and the name starts after it (#390).
    brand, taken = naming_brands.leading(words, shown, known.brands)
    rest = [replace(c, index=c.index - taken) for c in changes if c.index >= taken]
    return Suggested(
        name=sentence(shown[taken:]),
        words=[w.lower() for w in words[taken:]],
        changes=rest,
        unread=unread(words[taken:], rest, known.vocabulary),
        brand=brand,
    )


async def complete(
    db: AsyncSession, vendor_id: uuid.UUID, prefix: str, limit: int = 6
) -> list[dict[str, str]]:
    """Words that complete the one being typed in a Name (#385): what this vendor's
    words were learned to mean first, most confirmed first, then the vocabulary's,
    shortest first."""
    start = prefix.strip().casefold()
    if len(start) < 2 or not start.isalpha():
        return []
    learned = await line_words.expansions(db, vendor_id)
    counts: dict[str, int] = {}
    for found in learned.values():
        for e in found:
            if e.expansion.startswith(start) and e.expansion != start:
                counts[e.expansion] = max(counts.get(e.expansion, 0), e.count)
    out = [{"word": w, "source": "learned"} for w in sorted(counts, key=lambda w: (-counts[w], w))]
    known = await load(db)
    seen = set(counts)
    rest = sorted(
        (w for w in known.vocabulary.words if w.startswith(start) and w != start and w not in seen),
        key=lambda w: (len(w), w),
    )
    out += [{"word": w, "source": "vocabulary"} for w in rest]
    return out[:limit]
