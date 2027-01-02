"""What a reading of a receipt's lines comes to, before anything is written.

The lines stage and a re-read (04, 2S) both take the reader's answer through the
same steps: the deterministic passes, the price checks, the amounts looked for in
the scan, and the reconciliation against the printed total. :func:`assess` is
those steps, pure, so a re-check over a stored answer is the stage's own
judgement and not a copy of it.
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.ingest import lines as lines_stage
from app.ingest import structure
from app.ingest.lines import ParsedLine
from app.ingest.schemas import ReceiptLines
from app.ingest.witness import appears_in

# The purchase flags that come from reading the lines, as against the header or
# the scan. A re-read replaces these and leaves every other flag alone.
LINE_READING_FLAGS = frozenset(
    {
        "lines_unparsed",
        "lines_partial",
        "rows_not_read",
        "total_not_in_scan",
        "reconcile_mismatch",
        "decimals_restore_total",
        # The lines were read from the second transcript (#490).
        "read_fallback",
    }
)

# The line rules: what :func:`assess` makes of one reader's answer. A reading
# records the version it was assessed under (``rules_version`` in its ``lines``
# stage result and in a re-read's proposal), so the drafts read under older rules
# can be found and re-checked together (issue 382). Bump it with any change that
# can turn the same answer into different lines, flags or sums; a change only to
# the reader's prompt is a parser version (lines.GENERIC_PARSER_VERSION) instead,
# since only Read again reaches it. A reading without the key is older than 1.
# 1: printed rows, savings already in a price and the receipt's own checks (#376),
#    codes from the printed row (#379), a rate that names its currency (#383).
# 2: a weight printed with its gross in brackets, a weight printed above its item
#    that the model left out, and a saving read after a later item put back under
#    the item printed above it.
# 3: a tax table the model left out, read from its "<base> @ <rate>% = <amount>"
#    rows when the bases add up to the items (tax_from_print); an item's
#    regular-price note is no longer read as the receipt's savings total.
# 4: a count at a multi-buy price printed on a row of its own ("2 @ 2/5.00"), and
#    a weight labelled as one ("Manual Weight 3.40 lb @ 2.50 USD/lb"), join the item
#    they come to, rather than counting as a second purchase.
#    A donation added at the till and read as a discount is a fee (donation_paid).
# 5: a "free" row read as an item is a saving when it is the one the printed
#    savings total lacks (free_item_coupon).
# 6: a points row printed at 0.00 ("CLUB POINTS 0.00") is points_not_money, as a
#    points count read as an amount already was, so it never waits to be identified.
# 7: a payment row that prints the total before another amount (the cash back) is
#    not a row the model left out.
# 8: a rate priced per one unit ("0.88 USD/1lb") is a rate; a weight joins its item
#    past a regular-price row or a "Manual Weight" label printed between them, and
#    the label is dropped; a line read from a row with no amount takes the row
#    below that prints it (joined_row_below); a donation read as an item is a fee.
# 9: a one-word row with no amount of its own ("PRODUCE") read as an item is a
#    department heading, kept at zero (department_heading).
# 10: a copy of a repeated item row the model read once is put back when the receipt
#    then adds up, and listed as not read when it does not (repeated_row_restored);
#    a saving this store always printed for information counts for nothing on a
#    receipt that does not add up (saving_in_price_by_habit).
# 11: a savings total read as one more saving counts for nothing (savings_summary);
#    a coupon printed negative is still taken off where the other savings are
#    already in the price.
LINE_RULES_VERSION = 11


@dataclass
class Assessed:
    """The lines after every pass, the flags the reading raises, and the sums."""

    passes: structure.PostPasses
    reconciliation: dict[str, Any]
    flags: list[str] = field(default_factory=list)  # purchase flags, in the stage's order

    @property
    def lines(self) -> list[ParsedLine]:
        return self.passes.lines


def assess(
    result: ReceiptLines | None,
    receipt_text: str,
    printed_total: Decimal | None,
    header_tax: Decimal | None,
    *,
    unread_parts: list[int] | None = None,
    in_price_wordings: AbstractSet[str] = frozenset(),
) -> Assessed:
    passes = (
        structure.PostPasses([])
        if result is None
        else structure.post_passes(
            result, receipt_text, printed_total, header_tax, in_price_wordings
        )
    )
    parsed = passes.lines
    flags: list[str] = []
    if result is None:
        flags.append("lines_unparsed")
    elif unread_parts:
        # Some parts answered and some did not: keep what was read, and say that
        # lines are missing rather than let the receipt look complete (#60).
        flags.append("lines_partial")
    if passes.unread_rows:
        # Rows the scan prints like purchases that no line accounts for (#181),
        # kept with the receipt's checks so review can name them.
        flags.append("rows_not_read")
        passes.checks = {**(passes.checks or {}), "unread_rows": list(passes.unread_rows)}
    lines_stage.check_prices(parsed, printed_total)
    lines_stage.flag_amounts_not_in_scan(parsed, receipt_text)
    if printed_total is not None and not appears_in(printed_total, receipt_text):
        flags.append("total_not_in_scan")
    reconciliation = lines_stage.reconcile(parsed, printed_total, header_tax)
    if reconciliation["mismatch"]:
        flags.append("reconcile_mismatch")
        if lines_stage.restoring_decimals_reconciles(parsed, printed_total, header_tax):
            flags.append("decimals_restore_total")
    return Assessed(passes, reconciliation, flags)
