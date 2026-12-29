"""Alternatives in a note, `(or fern milk)` (#434): reading them; no database."""

import pytest

from app.recipes.alternatives import alternatives_of, as_note, has_own_amount


@pytest.mark.parametrize(
    ("note", "names"),
    [
        ("or fern milk", ("fern milk",)),
        ("Or  fern   milk OR oat milk", ("fern milk", "oat milk")),
        ("or fern milk, warmed", ("fern milk",)),
        ("chopped; or fern milk", ("fern milk",)),
        ("or fern milk; or fern milk; or oat milk", ("fern milk", "oat milk")),
        ("or orange", ("orange",)),
        ("or 1 tsp dried fern", ("1 tsp dried fern",)),
        # Not alternatives: a remark, an amount, or nothing.
        ("chopped or sliced", ()),
        ("organic", ()),
        ("or more to taste", ()),
        ("or as needed", ()),
        ("or", ()),
        ("or , or .", ()),
        ("", ()),
        (None, ()),
    ],
)
def test_reading_a_note(note: str | None, names: tuple[str, ...]) -> None:
    assert alternatives_of(note) == names


def test_an_amount_of_its_own_and_the_words_for_a_list() -> None:
    assert has_own_amount("1 tsp dried fern") and has_own_amount("½ cup fern milk")
    assert not has_own_amount("fern milk")
    assert as_note(("fern milk", "oat milk")) == "or fern milk or oat milk"
    assert as_note(("fern milk",), "200 g", "2") == "or fern milk for 200 g"
    assert as_note(("1 tsp dried fern", "oat milk"), "2 cups", "2") == (
        "or 1 tsp dried fern ×2 or oat milk for 2 cups"
    )
    assert as_note(()) is None and as_note((), "200 g") is None
