"""What a transcript did to the receipt's layout, for ``kerp reading-benchmark`` (#455, R2).

A vision transcriber can read a receipt out of order, or rewrite its price columns
as rows. Neither shows in the amounts it got right, so both are counted. Pure:
counts and a yes or no, never receipt text.
"""

from __future__ import annotations

import re
from statistics import median

from app.ingest.lines import ParsedLine, prints_an_amount
from app.ingest.printed_rows import receipt_rows

# How a till names its tax, totals and payment; a row counts only with an amount.
_CLOSING = re.compile(
    r"\b(?:tax|sub\s*total|total|balance|payment|tender(?:ed)?|change(?:\s+due)?|visa|"
    r"master\s*card|amex|debit|credit|cash|amount\s+paid)\b",
    re.IGNORECASE,
)
# "Price 3.49 You Pay 2.99 $": two column headings printed over the items, written
# out beside an item's own two prices.
_COLUMN_ROW = re.compile(r"^\W*price\W*\d[\d.,]*\W+you\s+pay\W*\d", re.IGNORECASE)


def items_first(text: str, lines: list[ParsedLine]) -> bool | None:
    """Whether the items come before the tax and payment block, as a till prints them.

    Judged by the middle item, so one item row that reads like a payment decides
    nothing. None when no item was matched to a row, or no such block was found.
    """
    rows = receipt_rows(text)
    items = {line.printed_row for line in lines if line.line_kind == "item" and line.printed_row}
    at = [n for n, row in enumerate(rows) if row in items]
    closing = [
        n
        for n, row in enumerate(rows)
        if row not in items and _CLOSING.search(row) and prints_an_amount(row)
    ]
    return median(at) < closing[0] if at and closing else None


def column_rows(text: str) -> int:
    """How many rows write the price columns out as words."""
    return sum(1 for row in receipt_rows(text) if _COLUMN_ROW.search(row))
