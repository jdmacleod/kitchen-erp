"""What a store's savings meant before, for a receipt the totals cannot settle.

One till prints "YOU SAVED 0.50" under a price that already has the saving off;
another takes the same words off the price. Nothing on the row says which, and
the printed total decides it for a receipt that adds up
(``printed_rows.savings_in_price``). A receipt with a misread line never adds up
either way, so every saving on it was subtracted, and review showed a gap made
mostly of savings rather than of the line to fix.

The household's committed receipts from that store know the answer. They give a
set of wordings (``services.saving_habits``), and :func:`savings_by_habit`
applies them. Pure: the wordings are passed in.
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from decimal import Decimal

from app.ingest.lines import RECONCILE_TOLERANCE, ParsedLine, reconcile
from app.services.normalize import normalize_receipt_text

# saving_in_price_by_habit: a saving worded as this store has always worded savings
#   already in the price, on a receipt that does not add up. Kept for a careful look.
HABIT_FLAG = "saving_in_price_by_habit"


def savings_by_habit(
    lines: list[ParsedLine],
    printed_total: Decimal | None,
    header_tax: Decimal | None,
    wordings: AbstractSet[str],
) -> None:
    """Count savings in ``wordings`` as already in the price, when that comes closer.

    Only on a receipt that does not add up as read, and only when the lines then
    come nearer the printed total. The receipt may still be off: what is left is
    the misread line's, and the receipt stays held for review.
    """
    if not wordings or printed_total is None:
        return

    def off_by() -> Decimal:
        return abs(Decimal(reconcile(lines, printed_total, header_tax)["difference"]))

    before = off_by()
    if before <= RECONCILE_TOLERANCE:
        return
    known = [
        line
        for line in lines
        if line.line_kind == "discount"
        and line.line_total > 0
        and normalize_receipt_text(line.raw_text) in wordings
    ]
    amounts = [line.line_total for line in known]
    for line in known:
        line.line_total = Decimal("0")
    closer = off_by() < before
    for line, amount in zip(known, amounts, strict=True):
        if closer:
            line.in_price_amount = amount
            line.flags.append(HABIT_FLAG)
        else:
            line.line_total = amount
