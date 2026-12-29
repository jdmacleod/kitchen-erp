"""A line's words at work: what converts it and what USDA offers it (#434). No database.

Lantern cheese is invented: a cup of it is 113 g shredded, 132 g diced.
"""

from __future__ import annotations

import uuid
from decimal import Decimal as D

import pytest

from app.models import RecipeIngredient
from app.services.recipe_bridges import _offer
from app.services.recipe_cost_lines import convert_line
from app.services.usda_review import MeasureOffer, ReviewGroup
from app.units import ConversionContext, ConversionFailure, Measure

GRAMS = {"cup, shredded": "113", "cup, diced": "132", "cup, melted": "244"}
BOTH = ("cup, shredded", "cup, diced")


def line(note: str | None = None, name: str = "lantern cheese") -> RecipeIngredient:
    return RecipeIngredient(
        raw_name=name, name_norm=name, note=note, qty=D(1), qty_kind="number", unit="cup"
    )


def grams(
    held: tuple[str, ...], note: str | None, words: str | None = None, density: str | None = None
) -> D | str:
    context = ConversionContext(
        "g",
        density_g_per_ml=D(density) if density else None,
        density_source="manual" if density else None,
        measures=tuple(Measure(label, D(GRAMS[label]), "usda", False) for label in held),
    )
    out = convert_line(D(1), line(note), context, words)
    return out.code if isinstance(out, ConversionFailure) else out.qty


@pytest.mark.parametrize(
    ("held", "note", "expected"),
    [
        (BOTH, "shredded", D(113)),
        (BOTH, "diced", D(132)),
        (BOTH, None, "no_density"),
        (BOTH, "not shredded", D(132)),  # one is ruled out, and one is left
        (BOTH, "diced, not shredded", D(132)),
        (("cup, shredded",), None, D(113)),
        (("cup, shredded",), "not shredded", "no_density"),
    ],
)
def test_a_line_converts_by_the_cup_it_names_and_never_by_one_it_rules_out(held, note, expected):
    assert grams(held, note) == expected


def test_an_alternative_is_measured_by_its_own_words():
    note = "diced; or fern cheese, shredded"
    assert grams(BOTH, note) == D(132)
    assert grams(BOTH, note, words="fern cheese, shredded") == D(113)
    # One the note says nothing of doesn't borrow the main ingredient's cut.
    assert grams(BOTH, "diced; or fern cheese", words="fern cheese") == "no_density"


def offered(offers: tuple[str, ...], note: str | None, held: tuple[str, ...] = ()) -> str | None:
    group = ReviewGroup(
        ingredient_id=uuid.uuid4(),
        name="Lantern cheese",
        canonical_unit="g",
        reconcile_state="linked",
        fdc_id=1008,
        usda_description=None,
        has_density=False,
        measures=[MeasureOffer(label, D(GRAMS[label]), label) for label in offers],
        held=frozenset(held),
    )
    offer = _offer(group, "no_density", line(note))
    return offer.measure_label if offer else None


@pytest.mark.parametrize(
    ("offers", "note", "held", "expected"),
    [
        (BOTH, "shredded", (), "cup, shredded"),
        (BOTH, None, (), None),
        (("cup, shredded",), None, (), "cup, shredded"),  # the only cup there is
        (("cup, shredded",), "not shredded", (), None),
        (("cup, shredded",), "diced", (), None),
        # Held ones count: a third would leave the plain line as it was.
        (("cup, melted",), None, BOTH, None),
        (("cup, melted",), "melted", BOTH, "cup, melted"),
    ],
)
def test_only_a_measure_that_would_convert_the_line_is_offered(offers, note, held, expected):
    assert offered(offers, note, held) == expected
