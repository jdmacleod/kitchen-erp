"""Lines the model read from a row that prints no amount: the amount is on the row
below, or the row is a department heading and there is none.

Split out of :mod:`app.ingest.structure`, which runs the passes in its order.
Pure: no I/O.
"""

from __future__ import annotations

import re
from decimal import Decimal

from app.ingest.lines import (
    _REGULAR_PRICE,
    QTY_FLAGS,
    ZERO_ROW_FLAGS,
    ParsedLine,
    prints_an_amount,
    reconcile,
)
from app.ingest.printed_rows import receipt_rows
from app.ingest.weights import _amounts, quantity_only, weight_label_only


def amount_from_row_below(
    lines: list[ParsedLine], receipt_text: str, rows_at: dict[int, int]
) -> None:
    """Join a line read from a row with no amount to the row below that prints it.

    The model can give a department heading the amount of the row under it::

        General
        Charity Round Up         0.40

    and an item whose name runs onto a second row comes out the same way. The
    line keeps the heading's text and takes the row below's, so the row that
    holds the money is the one the line names. Only when that row prints exactly
    the line's amount and nothing else does, it is not a weight or count (a name
    row over its weight is joined by ``merge_quantity_lines``), and no other line
    was read from it. The amount is never changed. The line is flagged
    ``joined_row_below``.
    """
    rows = receipt_rows(receipt_text)
    taken = set(rows_at.values())
    for line in lines:
        at = rows_at.get(line.seq)
        if line.line_kind != "item" or at is None or prints_an_amount(rows[at]):
            continue
        below = at + 1
        if below >= len(rows) or below in taken or quantity_only(rows[below]) is not None:
            continue
        if _amounts(rows[below]) != [line.line_total]:
            continue
        line.raw_text = f"{line.raw_text} {rows[below]}"
        line.printed_row = rows[below]
        rows_at[line.seq] = below
        taken.add(below)
        line.flags.append("joined_row_below")


# One word on a row of its own: "PRODUCE", "-- Bakery --", "DAIRY/EGGS".
_ONE_WORD = re.compile(r"\W*[A-Za-z][A-Za-z/&'-]{2,}\W*")


def _is_heading(line: ParsedLine, rows: list[str]) -> bool:
    """Whether the line's own printed row is one word and no amount. A name printed
    over its weight or count is an item, joined to that row or not."""
    row = line.printed_row
    if line.line_kind != "item" or row is None or _ONE_WORD.fullmatch(row) is None:
        return False
    if any(f in ZERO_ROW_FLAGS or (f in QTY_FLAGS and f != "qty_assumed") for f in line.flags):
        return False
    return not any(above == row and _over_a_quantity(rows, i) for i, above in enumerate(rows))


def _over_a_quantity(rows: list[str], at: int) -> bool:
    """Whether a weight or count follows the row, past the rows a till prints between an
    item and its weight: its regular price, or a label such as "Manual Weight"."""
    for below in rows[at + 1 :]:
        if weight_label_only(below) or _REGULAR_PRICE.match(below):
            continue
        return quantity_only(below) is not None
    return False


def department_headings(
    lines: list[ParsedLine],
    receipt_text: str,
    printed_total: Decimal | None,
    header_tax: Decimal | None = None,
) -> None:
    """A department heading read as an item counts for nothing (#455, R1).

    The vision transcriber keeps headings such as "PRODUCE" among the items, and
    the model lists them, at zero or at an amount from another row (a receipt's
    member saving). A line whose printed row is a single word with no amount is
    flagged ``department_heading`` and kept at zero for review. An amount it was
    read with is taken off only when the receipt then adds up more closely to its
    printed total: a one-word item whose price is printed elsewhere, or was lost
    by OCR, looks the same, and its money is not dropped on its wording alone.
    """
    rows = receipt_rows(receipt_text)
    found: set[int] = set()
    for line in lines:
        if not _is_heading(line, rows):
            continue
        if line.line_total != 0:
            if printed_total is None:
                continue
            amount = line.line_total
            before = abs(Decimal(reconcile(lines, printed_total, header_tax)["difference"]))
            line.line_total = Decimal("0")
            after = abs(Decimal(reconcile(lines, printed_total, header_tax)["difference"]))
            if after >= before:
                line.line_total = amount
                continue
        line.unit_price = None
        line.flags.append("department_heading")
        found.add(line.seq)
    for line in lines:
        if line.parent_seq in found:
            line.parent_seq = None  # nothing hangs off a heading
