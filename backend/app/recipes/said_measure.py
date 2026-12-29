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


_CLAUSE = re.compile(r"[,;]")


def _treatments(text: str | None) -> tuple[frozenset[str], frozenset[str]]:
    """How a food was cut or packed: the words that say so, and those ruled out ("not
    packed"), clause by clause. Degrees ("finely") say too little to count."""
    known = (prep_words() | _PACKING) - {"and"}
    done: set[str] = set()
    ruled_out: set[str] = set()
    for clause in _CLAUSE.split((text or "").casefold()):
        words = frozenset(_WORD.findall(clause))
        (ruled_out if words & _NEGATIONS else done).update(
            w for w in words & known if not w.endswith("ly")
        )
    return frozenset(done), frozenset(ruled_out)


def _line(raw_name: str | None, note: str | None) -> tuple[frozenset[str], frozenset[str]]:
    """The line's own words. Remarks naming an alternative ("or shredded fern cheese")
    are about another food."""
    own = (r for r in (note or "").split(";") if not alternatives_of(r))
    return _treatments(";".join([raw_name or "", *own]))


def says_how(raw_name: str | None, note: str | None) -> bool:
    """Whether the line says anything about how the food was cut or packed."""
    return any(_line(raw_name, note))


def ruled_out(label: str, raw_name: str | None, note: str | None) -> bool:
    """Whether the line says it isn't this measure: "not shredded" for "cup, shredded",
    or "packed" for "cup, not packed"."""
    done, never = _line(raw_name, note)
    is_done, is_never = _treatments(label.partition(",")[2])
    return bool(never & is_done or done & is_never)


def said_measure(labels: Iterable[str], raw_name: str | None, note: str | None) -> str | None:
    """The one label ("cup, shredded") whose qualifier the line's name or note says.

    ``labels`` are the measures that qualify the line's own unit.
    """
    done, never = _line(raw_name, note)
    if not done and not never:
        return None
    fits = []
    for label in labels:
        is_done, is_never = _treatments(label.partition(",")[2])
        if (done & is_done or never & is_never) and not ruled_out(label, raw_name, note):
            fits.append(label)
    return fits[0] if len(fits) == 1 else None
