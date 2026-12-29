"""What one piece of an ingredient gives of another: 1 lime gives 30 ml of juice (#524).

The yield is a household's own estimate, passed in; nothing here knows a fruit.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Context, Decimal

from app.units.convert import CanonicalQty, Provenance

_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_SIX = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class MadeFrom:
    """One piece of ``source`` gives ``yield_qty``, in the made ingredient's canonical unit."""

    source: str
    yield_qty: Decimal
    confirmed: bool

    def __post_init__(self) -> None:
        if self.yield_qty <= 0:
            raise ValueError("a piece must give more than nothing")


def pieces_for(qty: CanonicalQty, made_from: MadeFrom) -> CanonicalQty:
    """How many pieces of the source give ``qty``; never rounded to whole ones.

    The provenance is ``made_from``, over whatever bridge ``qty`` itself crossed, so
    an estimate at either step leaves the result resting on it.
    """
    inner = qty.provenance
    return CanonicalQty(
        _CTX.divide(qty.qty, made_from.yield_qty),
        "each",
        Provenance(
            "made_from",
            "manual",
            made_from.confirmed,
            f"1 {made_from.source} gives {made_from.yield_qty} {qty.unit}",
            via=inner if inner.bridge_kind != "none" else None,
        ),
    )


def whole_pieces(pieces: Decimal) -> Decimal:
    """The pieces to buy: rounded up, a trace left by a unit's division counting for
    nothing, so three of them never read as four."""
    settled = pieces.quantize(_SIX, rounding=ROUND_HALF_EVEN) if pieces >= _SIX else pieces
    return settled.to_integral_value(rounding=ROUND_CEILING)
