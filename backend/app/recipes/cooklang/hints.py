"""Ingredient lines that don't say what their writer meant.

References (issue 367): lines that read as a reference but are written as an ingredient.

`@sauce{1%portion}` in a recipe with a `= Sauce` section, or `@noodles{1%portion}`
after `@noodles{1%lb}`, become ingredient lines of their own: unmatched, or a
measure that never converts. `kerp recipes lint` lists them with the `@&` form
that says what was meant, and the recipe page shows it at the step (issue 434).
Pure, like the parser.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.recipes.cooklang.model import IngredientRef, Recipe
from app.recipes.cooklang.references import name_key
from app.units.parse import UnitParseFailure


@dataclass(frozen=True, slots=True)
class ReferenceHint:
    line: int
    written: str  # the name as written
    suggestion: str  # the `@&` form to write instead
    why: str
    column: int = 0  # where the `@` token starts on its line, from 0


def _quantity_text(ref: IngredientRef) -> str:
    return "{…}" if ref.unit_text or ref.quantity.kind != "none" else "{}"


def reference_hints(recipe: Recipe) -> list[ReferenceHint]:
    """Each ingredient line that names an earlier section, or repeats an earlier
    ingredient in a measure of its own that doesn't convert."""
    hints: list[ReferenceHint] = []
    sections: dict[str, int] = {}
    first: dict[str, IngredientRef] = {}
    for number, section in enumerate(recipe.sections, start=1):
        for step in section.steps:
            for ref in step.ingredients:
                key = name_key(ref.raw_name)
                if ref.reference or ref.ref_path:  # `@./…` names another recipe (#526)
                    continue
                if key in sections:
                    hints.append(
                        ReferenceHint(
                            ref.line,
                            ref.raw_name,
                            f"@&(={sections[key]}){ref.raw_name}{_quantity_text(ref)}",
                            f"names section {sections[key]}",
                            ref.span[0],
                        )
                    )
                elif key in first and _new_measure(first[key], ref):
                    hints.append(
                        ReferenceHint(
                            ref.line,
                            ref.raw_name,
                            f"@&{ref.raw_name}{{}}",
                            f"repeats the ingredient from line {first[key].line}",
                            ref.span[0],
                        )
                    )
                first.setdefault(key, ref)
        if section.name:
            sections.setdefault(name_key(section.name), number)
    return hints


def alias_hints(recipe: Recipe) -> list[ReferenceHint]:
    """Each ingredient whose name starts with `|`, or still holds one: `|` only
    gives a display name (`@white wine|wine{}`), and CookLang has no way to say
    "this or that". The first food is the ingredient; the others go in its note."""
    hints: list[ReferenceHint] = []
    for section in recipe.sections:
        for step in section.steps:
            for ref in step.ingredients:
                if "|" not in ref.raw_name:
                    continue
                names = [p.strip() for p in ref.raw_name.split("|") if p.strip()]
                if not names:  # `@|{}` names nothing, so there is nothing to suggest
                    continue
                first, *others = names
                note = f"(or {' or '.join(others)})" if others else ""
                hints.append(
                    ReferenceHint(
                        ref.line,
                        ref.raw_name,
                        f"@{first}{_quantity_text(ref)}{note}",
                        "names no ingredient before its '|', which only gives a display name",
                        ref.span[0],
                    )
                )
    return hints


def _always_costed(_name: str) -> bool:
    return False


def repeat_hints(
    recipe: Recipe, never_costed: Callable[[str], bool] = _always_costed
) -> list[ReferenceHint]:
    """Each bare repeat (`@onion{}`) of an ingredient its first line measured.

    It is a line of its own with no amount, so it reads "Not costed"; `@&onion{}`
    says it is the same onion. A bare name can also be meant ("more salt"), so
    this is advice and never fails `kerp recipes lint --strict`. A name that is
    also an earlier section is `reference_hints`' to explain, and a name
    ``never_costed`` says yes to (salt, water) needs no amount: "a pinch of
    @salt{}" is fine. `@&onion{}` always means the first onion, so when that one
    has no amount there is nothing to suggest.
    """
    hints: list[ReferenceHint] = []
    sections: set[str] = set()
    first: dict[str, IngredientRef] = {}
    for section in recipe.sections:
        for step in section.steps:
            for ref in step.ingredients:
                key = name_key(ref.raw_name)
                if ref.reference or ref.ref_path or key in sections:
                    continue
                earlier = first.setdefault(key, ref)
                if (
                    ref.quantity.kind == "none"
                    and earlier.quantity.kind != "none"
                    and not never_costed(ref.raw_name)
                ):
                    hints.append(
                        ReferenceHint(
                            ref.line,
                            ref.raw_name,
                            f"@&{ref.raw_name}{{}}",
                            f"repeats the ingredient from line {earlier.line} without an amount",
                            ref.span[0],
                        )
                    )
        if section.name:
            sections.add(name_key(section.name))
    return hints


def hints_by_place(
    recipe: Recipe, never_costed: Callable[[str], bool] = _always_costed
) -> dict[tuple[int, int], list[ReferenceHint]]:
    """Every hint, by the line and column of the ingredient token it is about."""
    out: dict[tuple[int, int], list[ReferenceHint]] = {}
    repeats = repeat_hints(recipe, never_costed)
    for hint in (*reference_hints(recipe), *alias_hints(recipe), *repeats):
        out.setdefault((hint.line, hint.column), []).append(hint)
    return out


def _forms(unit: str | None) -> set[str]:
    """A measure word with its plural folded, so "clove" and "cloves" are one measure."""
    key = name_key(unit or "")
    return {key, key.removesuffix("s"), key.removesuffix("es")}


def _new_measure(earlier: IngredientRef, later: IngredientRef) -> bool:
    """A repeat in a measure that doesn't convert and isn't the first one's ("1 portion")."""
    return isinstance(later.unit, UnitParseFailure) and not (
        _forms(earlier.unit_text) & _forms(later.unit_text)
    )
