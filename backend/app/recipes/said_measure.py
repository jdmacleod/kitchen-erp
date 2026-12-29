"""Which of an ingredient's qualified measures a recipe line names (#434).

USDA weighs a cup of cheese by how it was cut: "cup, shredded", "cup, diced". A line
that says so, `@shredded lantern cheese{1%cup}` or `@lantern cheese{1%cup}(shredded)`,
means that one. Nothing is guessed: the line's word has to fit exactly one of them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.recipes.alternatives import alternatives_of
from app.recipes.prep import prep_words

_WORD = re.compile(r"[a-z]+")
# Said of a measure, though not something done to a name.
_PACKING = frozenset({"packed", "whole"})
# "not packed" is the opposite of the word it holds.
_NEGATIONS = frozenset({"no", "not", "un", "without"})


def _treatments(text: str | None) -> frozenset[str]:
    """The words for how a food was cut or packed; degrees ("finely") say too little."""
    words = frozenset(_WORD.findall((text or "").casefold()))
    if words & _NEGATIONS:
        return frozenset()
    known = (prep_words() | _PACKING) - {"and"}
    return frozenset(w for w in words & known if not w.endswith("ly"))


def said_measure(labels: Iterable[str], raw_name: str | None, note: str | None) -> str | None:
    """The one label ("cup, shredded") whose qualifier the line's name or note says.

    ``labels`` are the measures that qualify the line's own unit. Remarks naming an
    alternative ("or shredded fern cheese") are about another food.
    """
    said = _treatments(raw_name)
    for remark in (note or "").split(";"):
        if not alternatives_of(remark):
            said |= _treatments(remark)
    if not said:
        return None
    fits = [label for label in labels if said & _treatments(label.partition(",")[2])]
    return fits[0] if len(fits) == 1 else None
