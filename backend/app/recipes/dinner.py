"""What each recipe needs and how sure it is that a kitchen has it (21, 6G; 22, 5B).

Pure: the service reads the rows. A recipe used inside another brings its own
ingredients, by the same rule that puts them on a shopping list (``recipe_expand``).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

Group = Literal["ready", "check", "one", "two", "more"]
# What a kitchen is thought to have of one ingredient.
Standing = Literal["have", "check", "missing"]


@dataclass(frozen=True, slots=True)
class Line:
    raw_name: str
    resolution: str
    ingredient_id: uuid.UUID | None = None
    ref_recipe_id: uuid.UUID | None = None
    # The recipe that makes this ingredient, when the household has none to buy.
    made_by: uuid.UUID | None = None
    has_qty: bool = True


@dataclass(frozen=True, slots=True)
class Source:
    """A recipe as something another can be made from."""

    lines: Sequence[Line]
    readable: bool = True
    has_yield: bool = False


@dataclass(slots=True)
class Needs:
    ingredients: dict[uuid.UUID, None] = field(default_factory=dict)  # in order, each once
    # Lines nothing can be said about: not matched, or a recipe that can't be followed.
    unknown: dict[str, None] = field(default_factory=dict)


def needs(
    recipe_id: uuid.UUID,
    sources: Mapping[uuid.UUID, Source],
    within: frozenset[uuid.UUID] = frozenset(),
    out: Needs | None = None,
) -> Needs:
    """Every ingredient a recipe takes, through any it is made from."""
    out = Needs() if out is None else out
    here = within | {recipe_id}
    for line in sources[recipe_id].lines:
        if line.resolution in ("negligible", "ignored"):
            continue
        reference = line.resolution == "recipe"
        target = line.ref_recipe_id if reference else line.made_by
        source = sources.get(target) if target is not None else None
        if (
            target is not None
            and source is not None
            and target not in here
            and source.readable
            and source.has_yield
            and line.has_qty
        ):
            needs(target, sources, here, out)
        elif not reference and line.ingredient_id is not None:
            out.ingredients.setdefault(line.ingredient_id)
        else:
            out.unknown.setdefault(line.raw_name)
    return out


def group(missing: int, unsure: int) -> Group:
    """Which group a recipe is in: ``unsure`` counts what is to be checked and what
    isn't matched, so neither is ever in the first (5B.1, 5B.2)."""
    if missing == 0:
        return "check" if unsure else "ready"
    return "one" if missing == 1 else "two" if missing == 2 else "more"
