"""The receipt's own savings total, read as one more saving.

A till prints what all its savings come to ("VERIFIED TOTAL SAVINGS 6.20"),
sometimes above the items. Read as a discount, it takes every saving off twice,
and the lines then match the printed total neither with the savings taken off nor
with them already in the prices.
"""

from __future__ import annotations

from decimal import Decimal

from app.ingest.lines import RECONCILE_TOLERANCE, ParsedLine, printed_text, reconcile
from app.ingest.printed_rows import names_savings_total

# savings_summary: a row that totals the savings read on their own lines counts
#   for nothing.
SUMMARY_FLAG = "savings_summary"


def savings_summary_rows(
    lines: list[ParsedLine], printed_total: Decimal | None, header_tax: Decimal | None
) -> None:
    """A savings total read as a discount counts for nothing, when the others come to it.

    Its wording alone is not enough: "YOU SAVED 1.00" is also how a till prints one
    item's saving. The row must name a total and be exactly what the other savings
    come to, on a receipt that does not add up as read. Kept as an item at zero for
    review to see, flagged ``savings_summary``.
    """
    if printed_total is None:
        return
    off_by = abs(Decimal(reconcile(lines, printed_total, header_tax)["difference"]))
    if off_by <= RECONCILE_TOLERANCE:
        return
    savings = [line for line in lines if line.line_kind == "discount" and line.line_total > 0]
    everything = sum((line.line_total for line in savings), Decimal("0"))
    for line in savings:
        if not names_savings_total(printed_text(line)):
            continue
        # Two savings at least: one saving and its total may be two equal savings.
        if len(savings) < 3 or everything - line.line_total != line.line_total:
            continue
        line.line_kind = "item"
        line.line_total = Decimal("0")
        line.parent_seq = None
        line.unit_price = None
        line.flags.append(SUMMARY_FLAG)
        for other in lines:
            if other.parent_seq == line.seq:
                other.parent_seq = None
        return
