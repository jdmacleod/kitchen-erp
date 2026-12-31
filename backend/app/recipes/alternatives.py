"""Alternatives in an ingredient's note: `@lantern cream{1/4%cup}(or fern milk)` (#434).

Cooklang has no syntax for "this or that", so a note says it, and files stay valid
Cooklang. A note can hold several remarks parted by semicolons ("chopped; or fern
milk"); each that starts with "or" names alternatives, more of them parted by
another "or". Pure: matching a name to an ingredient is the caller's.
"""

from __future__ import annotations

# "or more", "or to taste", "or as needed": about the amount, not another food.
_NOT_A_FOOD = frozenset(
    {"a", "about", "any", "as", "enough", "less", "more", "other", "so", "to", "until", "use"}
)


def alternatives_of(note: str | None) -> tuple[str, ...]:
    """The alternatives a note names, as written and in order, each once.

    What follows a comma describes the food ("or fern milk, warmed") and is dropped.
    """
    return tuple(described_alternatives(note))


def described_alternatives(note: str | None) -> dict[str, str]:
    """Each alternative with everything the note says of it: "fern milk" and "fern
    milk, warmed"."""
    out: dict[str, str] = {}
    for remark in (note or "").split(";"):
        words = remark.split()
        if not words or words[0].casefold() != "or":
            continue
        name: list[str] = []
        for word in [*words[1:], "or"]:
            if word.casefold() != "or":
                name.append(word)
                continue
            said = " ".join(name)
            text = said.split(",")[0].strip(" .")
            if text and text.split()[0].casefold() not in _NOT_A_FOOD and text not in out:
                out[text] = said
            name = []
    return out


def has_own_amount(name: str) -> bool:
    """ "1 tsp dried fern": an amount of its own, so the line's amount isn't its."""
    return name[0].isnumeric()


def as_note(names: tuple[str, ...], amount: str | None = None, scale: str = "1") -> str | None:
    """The alternatives in words for a shopping list: "or fern milk or oat milk for 200 g".

    ``amount`` is the scaled amount they may replace, since a list item can hold more
    than this line's. One with its own amount keeps it as written and says how many
    times it is needed: "or 1 tsp dried fern ×2".
    """
    if not names:
        return None
    said = [f"{n} ×{scale}" if scale != "1" and has_own_amount(n) else n for n in names]
    return f"or {' or '.join(said)}" + (f" for {amount}" if amount else "")
