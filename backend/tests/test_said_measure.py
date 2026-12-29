"""A line's own word picks between "cup, shredded" and "cup, diced" (#434)."""

import pytest

from app.recipes.said_measure import said_measure

CUPS = ("cup, diced", "cup, shredded", "cup, melted")


@pytest.mark.parametrize(
    ("raw_name", "note", "expected"),
    [
        ("lantern cheese", "shredded", "cup, shredded"),
        ("Shredded lantern cheese", None, "cup, shredded"),
        ("lantern cheese", "finely diced; divided", "cup, diced"),
        ("lantern cheese", None, None),
        ("lantern cheese", "sliced", None),
        ("lantern cheese", "diced or shredded", None),  # two fit: neither
        ("lantern cheese", "not shredded", None),
        ("lantern cheese", "or shredded fern cheese", None),  # about the other food
        ("lantern cheese", "diced; or shredded fern cheese", "cup, diced"),
        (None, None, None),
    ],
)
def test_the_word_has_to_fit_exactly_one(raw_name, note, expected):
    assert said_measure(CUPS, raw_name, note) == expected


def test_one_word_of_a_longer_qualifier_is_enough():
    labels = ("cup, chopped or diced", "cup, sliced")
    assert said_measure(labels, "sorrel", "diced") == "cup, chopped or diced"


def test_packing_and_degree():
    labels = ("cup, packed", "cup, not packed")
    assert said_measure(labels, "fern sugar", "packed") == "cup, packed"
    assert said_measure(("cup, finely crumbled",), "fern", "finely grated") is None
    assert said_measure((), "fern sugar", "packed") is None
