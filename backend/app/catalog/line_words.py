"""What a receipt line's words stand for, learned from the names people give (#388).

A vendor prints the same abbreviations on every receipt: "YGRT" for yogurt,
"BNLS" for boneless. Naming one line teaches the whole word. ``align`` pairs each
printed word with the one word of the product's name it abbreviates, and pairs
nothing it can't be sure of. Pure: no database, no I/O.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.catalog.names import singular_word
from app.units import UnitParseFailure, parse_unit

_LETTERS = re.compile(r"[a-z]+")
_DIGIT = re.compile(r"\d")
# A name word an abbreviation can stand for: shorter ones ("of", "in") are glue.
_MIN_EXPANSION = 3
_VOWELS = frozenset("aeiou")


def _abbreviates(word: str, expansion: str) -> bool:
    """True when ``word`` keeps ``expansion``'s first letter and the rest in order."""
    if len(word) >= len(expansion) or word[0] != expansion[0]:
        return False
    rest = iter(expansion[1:])
    return all(c in rest for c in word[1:])


def _printed_words(raw_text_norm: str) -> list[str]:
    """The line's words that could be abbreviations: letters only, no unit codes."""
    out: list[str] = []
    for token in raw_text_norm.lower().split():
        if len(token) < 2 or not token.isalpha():
            continue
        if not isinstance(parse_unit(token), UnitParseFailure):
            continue
        out.append(token)
    return out


def align(raw_text_norm: str, product_name: str) -> list[tuple[str, str]]:
    """Each printed word and the name word it abbreviates, when exactly one fits.

    A word already in the name (or its singular) teaches nothing, and neither does
    one that two name words could stand for: "CHK" against "chicken chunks".
    """
    name_words = list(dict.fromkeys(_LETTERS.findall(product_name.lower())))
    whole = set(name_words) | {singular_word(w) for w in name_words}
    candidates = [w for w in name_words if len(w) >= _MIN_EXPANSION]
    pairs: list[tuple[str, str]] = []
    for word in dict.fromkeys(_printed_words(raw_text_norm)):
        if word in whole or singular_word(word) in whole:
            continue
        fits = [w for w in candidates if _abbreviates(word, w)]
        if len(fits) == 1:
            pairs.append((word, fits[0]))
    return pairs


# --- is a page about the line? (#684) --------------------------------------------

# Words any two descriptions may have in common.
_GLUE = frozenset({"and", "the", "with", "for", "from", "per", "our"})
# A cut-off word is sure only at this length: "CHOC" is chocolate, "CAR" could be anything.
_MIN_PREFIX = 4


def _plain(text: str) -> str:
    """Lower case without accents: a receipt prints JALAPENO."""
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)
    )


def _stands_for(word: str, other: str) -> bool:
    """True when ``word`` is ``other`` shortened: half its letters, or its beginning."""
    if len(word) * 2 >= len(other) and _abbreviates(word, other):
        return True
    return len(word) >= _MIN_PREFIX and other.startswith(word)


def shares_a_word(
    raw_text_norm: str, texts: Iterable[str | None], learned: Mapping[str, Iterable[str]]
) -> bool:
    """False when the line and the texts are, by their words, about different things.

    One word in common is enough: itself, its singular, what it was learned to stand
    for, or a word it plainly shortens. With nothing to compare on either side, such as
    a line that is only a code, there is nothing to doubt, so the answer is True.
    """
    # "SALT/PEPPER" is two words here; a token with a digit is a code or a size.
    words = (_LETTERS.findall(t) for t in _plain(raw_text_norm).split() if not _DIGIT.search(t))
    printed = [w for w in _printed_words(" ".join(w for ws in words for w in ws)) if w not in _GLUE]
    found = {w for t in texts if t for w in _LETTERS.findall(_plain(t))} - _GLUE
    if not any(len(w) >= _MIN_EXPANSION for w in printed) or not found:
        return True
    found |= {singular_word(w) for w in found}
    for word in printed:
        meanings = {word, singular_word(word), *learned.get(word, ())}
        meanings |= {singular_word(m) for m in meanings}
        if meanings & found:
            return True
        if len(word) >= _MIN_EXPANSION and any(_stands_for(word, w) for w in found):
            return True
    return False


# --- a suggested name from the printed words (#384) -----------------------------


@dataclass(frozen=True)
class WordChange:
    """One printed word shown as another in the suggested name."""

    index: int
    printed: str
    shown: str
    source: Literal["learned", "spelling", "vocabulary", "store_prefix"]


@dataclass(frozen=True)
class Vocabulary:
    """The words an abbreviation may stand for, indexed by first letter."""

    words: frozenset[str]
    by_first: Mapping[str, tuple[str, ...]]

    @classmethod
    def of(cls, texts: Iterable[str | None]) -> Vocabulary:
        words = frozenset(
            w
            for text in texts
            if text
            for w in _LETTERS.findall(text.lower())
            if len(w) >= _MIN_EXPANSION
        )
        first: dict[str, list[str]] = {}
        for w in sorted(words):
            first.setdefault(w[0], []).append(w)
        return cls(words, {k: tuple(v) for k, v in first.items()})

    def knows(self, word: str) -> bool:
        return word in self.words or singular_word(word) in self.words

    def fits(self, word: str) -> list[str]:
        """The vocabulary words ``word`` could stand for, alphabetically: it keeps
        their first letter, the rest in order, and half their letters at least."""
        return [
            w
            for w in self.by_first.get(word[:1], ())
            if len(word) * 2 >= len(w) and _abbreviates(word, w)
        ]

    def expansion(self, word: str) -> str | None:
        """The one word ``word`` fits, when it also ends in the same letter.

        With no confirmation behind it, a guess is made only for a word shaped
        like an abbreviation: three letters or more, no vowel after the first
        ("YGRT", "MSTRD"). A word with vowels ("WINES", "CANS") may be a plain
        word, so it waits to be learned.

        The guess is made only when the word fits one vocabulary word (a word
        and its plural are one). Sharing the last letter is asked of that one
        word, never used to choose between two: "ZNL" ends like "zonkel", but a
        printer that drops a last vowel makes it "zinlo" just as well. A second
        fit leaves the word as printed until a person names it.
        """
        if len(word) < _MIN_EXPANSION or _VOWELS.intersection(word[1:]):
            return None
        fits = self.fits(word)
        if len({singular_word(w) for w in fits}) != 1:
            return None
        return next((w for w in fits if w[-1] == word[-1]), None)


def _learned_expansion(word: str, learned: Mapping[str, Sequence[tuple[str, int]]]) -> str | None:
    """The most confirmed learned expansion, unless another is confirmed as often."""
    found = sorted(learned.get(word, ()), key=lambda e: -e[1])
    if not found or (len(found) > 1 and found[0][1] == found[1][1]):
        return None
    return found[0][0]


def suggest_words(
    words: Sequence[str],
    *,
    learned: Mapping[str, Sequence[tuple[str, int]]],
    spelled: Mapping[str, str],
    vocabulary: Vocabulary,
) -> list[WordChange]:
    """How each printed word should be shown, in order of trust.

    A word the vocabulary knows stays. Otherwise: this vendor's (or any vendor's)
    learned expansion, then a one-edit spelling fix, then the vocabulary word it
    abbreviates when it fits no other. Two answers mean no change: a second
    vocabulary fit, or two meanings the vendor taught equally often (and then the
    vocabulary isn't asked either).
    ``learned`` maps a word to (expansion, count) pairs, ``spelled`` a word to its
    fix, both casefolded.
    """
    changes: list[WordChange] = []
    for i, printed in enumerate(words):
        word = printed.casefold()
        if not word.isalpha() or vocabulary.knows(word):
            continue
        if not isinstance(parse_unit(word), UnitParseFailure):
            continue
        if word in learned:
            # This vendor taught the word: its answer, or none when two tie.
            if shown := _learned_expansion(word, learned):
                changes.append(WordChange(i, word, shown, "learned"))
        elif shown := spelled.get(word):
            changes.append(WordChange(i, word, shown.casefold(), "spelling"))
        elif shown := vocabulary.expansion(word):
            changes.append(WordChange(i, word, shown, "vocabulary"))
    return changes


def unread(words: Sequence[str], changes: Sequence[WordChange], vocabulary: Vocabulary) -> int:
    """How many printed words the name still shows as printed without knowing them."""
    changed = {c.index for c in changes}
    return sum(
        1
        for i, printed in enumerate(words)
        if i not in changed
        and (word := printed.casefold()).isalpha()
        and not vocabulary.knows(word)
        and isinstance(parse_unit(word), UnitParseFailure)
    )
