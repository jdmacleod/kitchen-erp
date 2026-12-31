"""What one piece gives of another ingredient (#524): pure, exact, unconfirmed until said."""

from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.units import CanonicalQty, ConversionContext, Provenance, convert
from app.units.derive import MadeFrom, pieces_for, whole_pieces

amounts = st.decimals(min_value="0.001", max_value="10000", places=3)
NONE = Provenance("none")


def test_juice_as_a_count_of_the_fruit():
    # 45 ml at 30 ml a lime is a lime and a half; it is never rounded up here.
    out = pieces_for(CanonicalQty(D("45"), "ml", NONE), MadeFrom("moonlime", D("30"), True))
    assert (out.qty, out.unit) == (D("1.5"), "each")
    assert out.provenance.bridge_kind == "made_from" and out.provenance.via is None
    assert out.provenance.detail == "1 moonlime gives 30 ml"
    assert out.provenance.rests_on_unconfirmed is False


def test_an_estimate_at_either_step_is_unconfirmed():
    context = ConversionContext("g", density_g_per_ml=D("2"), density_source="manual")
    crossed = convert(D("10"), "ml", context)
    assert isinstance(crossed, CanonicalQty)
    assert pieces_for(crossed, MadeFrom("moonlime", D("5"), True)).provenance.rests_on_unconfirmed
    plain = CanonicalQty(D("1"), "ml", NONE)
    assert pieces_for(plain, MadeFrom("moonlime", D("5"), False)).provenance.rests_on_unconfirmed


@pytest.mark.parametrize("nothing", ["0", "-1"])
def test_a_piece_gives_something(nothing: str):
    with pytest.raises(ValueError, match="more than nothing"):
        MadeFrom("moonlime", D(nothing), True)


@given(amounts, amounts)
def test_the_pieces_give_the_amount_back(pieces: D, per: D):
    made_from = MadeFrom("moonlime", per, True)
    assert pieces_for(CanonicalQty(pieces * per, "ml", NONE), made_from).qty == pieces


def test_whole_pieces_round_up_but_not_for_a_trace():
    assert [whole_pieces(D(q)) for q in ("1.5", "2", "0.01", "3.0000000000000000000000001")] == [
        D(2),
        D(2),
        D(1),
        D(3),
    ]
