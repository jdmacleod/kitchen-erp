"""Rows the model left out: found, put back when the print proves it, or listed.

:func:`rows_not_read` lists rows priced like a purchase that no line accounts
for. It asks whether a row's text was read at all, so it cannot see a row printed
twice and read once; :func:`lost_repeats` finds those. :func:`with_repeats` gives
the model's answer with the lost copies back in their places, and
``structure.post_passes`` keeps it only when the receipt then adds up.

Receipt text is untrusted: it is matched and searched, never interpreted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from app.ingest.lines import _REGULAR_PRICE, ParsedLine, _amounts, parse_model_lines, quantity_only
from app.ingest.printed_rows import anchor_rows, receipt_rows, row_key
from app.ingest.schemas import ReceiptLines

# A row priced like a purchase: an amount at its end with at most a tax letter or
# two after it, or digits that lost their decimal point followed by a tax letter.
_PRICED_ROW = re.compile(r"(?:\d+[.,]\d{2}\s*[A-Za-z*]{0,2}|(?<![\d.,])\d{3,4}\s*[A-Z])\s*$")
_WORD = re.compile(r"[A-Za-z]{3,}")
# Rows that are not purchases even when priced: totals, tax, payment and change,
# the store's own details, loyalty points and savings summaries. OCR's 0 for O
# and 1 for l are allowed in the total words.
_NOT_A_PURCHASE = re.compile(
    r"\b(?:sub\s*t[o0]ta[l1]|t[o0]ta[l1]|tax|ba[l1]ance|bal|change|cash|visa|master|amex|debit|credit|"
    r"tend\w*|amount|approv\w*|account|auth|payment|paid|store|term\w*|trans\w*|tel\w*|"
    r"phone|points?|pts|reward\w*|sav\w*|you|card)\b"
    r"|[#%=]|\(\d{3}\)|\d{3}-\d{4}|\d:\d{2}",
    re.IGNORECASE,
)
_MAX_UNREAD = 20


def _key(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def rows_not_read(
    lines: list[ParsedLine],
    receipt_text: str,
    taken: list[str],
    printed_total: Decimal | None = None,
) -> list[str]:
    """Rows printed like a purchase that no line accounts for (pattern 5).

    The model sometimes leaves a row out, most often one whose amount OCR
    garbled. Nothing is invented for it: the rows are only listed, so review
    can say that some printed rows were not read. A row counts when it lies
    between the first and last rows that were read, has a word and an amount
    (or the digits of one, with a tax letter) at its end, is not a total, tax,
    payment, store-detail, points or savings row, does not print an amount
    within a tenth of the receipt's total or at least everything read (the
    total or a payment, under a name OCR garbled), and matches no line that was
    read or row a pass took out.
    """
    rows = [row for row in receipt_text.splitlines() if row.strip()]
    if not rows or not lines:
        return []
    keys = [_key(row) for row in rows]
    read = [_key(text) for text in [line.raw_text for line in lines] + taken]
    read = [k for k in read if k]

    def accounted(i: int) -> bool:
        return any(k == keys[i] or (len(k) > 6 and (k in keys[i] or keys[i] in k)) for k in read)

    read_items = sum((line.line_total for line in lines if line.line_kind == "item"), Decimal(0))
    seen = [i for i in range(len(rows)) if accounted(i)]
    if not seen:
        return []
    unread: list[str] = []
    for i in range(seen[0] + 1, seen[-1]):
        row = rows[i]
        if accounted(i) or not _WORD.search(row) or not _PRICED_ROW.search(row):
            continue
        if _NOT_A_PURCHASE.search(row) or _REGULAR_PRICE.search(row) or quantity_only(row):
            continue
        amounts = _amounts(row)
        if amounts and amounts[-1] >= read_items:
            continue  # the total or a payment of it, under a name OCR garbled
        if printed_total and any(abs(a - printed_total) * 10 <= printed_total for a in amounts):
            continue  # a payment row: the total first, then the cash back
        unread.append(row.strip())
        if len(unread) == _MAX_UNREAD:
            break
    return unread


# --- A row printed more often than it was read ------------------------------


@dataclass(frozen=True)
class LostRepeat:
    """A copy of an item's row that no line was read from."""

    row: str  # as printed
    twin: int  # the index, in the model's answer, of the line read from the same row
    before: int  # the index, in the model's answer, of the line printed next


def lost_repeats(result: ReceiptLines, receipt_text: str) -> list[LostRepeat]:
    """Copies of an item's row that the model read fewer times than it is printed.

    Two of the same thing rung up one by one print two identical rows, and the
    model sometimes answers with one. A copy counts when its letters and digits
    are exactly those of the row an item was matched to, it is priced like a
    purchase, and no line was matched to it. An item read at anything but its
    row's own amount (both copies as one line) has no lost copy. Rows after the
    first total under the last line read, such as a card slip's, are not looked at.
    """
    lines = parse_model_lines(result)
    rows = receipt_rows(receipt_text)
    line_at = {row: seq - 1 for seq, row in anchor_rows(lines, receipt_text).items()}
    if not line_at:
        return []
    twins: dict[str, int] = {}
    for row, n in line_at.items():
        amounts = _amounts(rows[row])
        if lines[n].line_kind == "item" and amounts and amounts[-1] == lines[n].line_total:
            twins.setdefault(row_key(rows[row]), n)
    lost: list[LostRepeat] = []
    last = max(line_at)
    for i in range(min(line_at) + 1, len(rows)):
        if i in line_at:
            continue
        row = rows[i]
        if _NOT_A_PURCHASE.search(row):
            if i > last:
                break
            continue
        twin = twins.get(row_key(row))
        if twin is None or not _WORD.search(row) or not _PRICED_ROW.search(row):
            continue
        before = min((n for at, n in line_at.items() if at > i), default=len(lines))
        lost.append(LostRepeat(row, twin, before))
    return lost[:_MAX_UNREAD]


def with_repeats(result: ReceiptLines, lost: list[LostRepeat]) -> tuple[ReceiptLines, set[int]]:
    """The model's answer with the lost copies back, and the indexes they took.

    Each goes before the line printed next. A saving or deposit printed right
    under a copy was attached to whatever item was read above it, so it loses
    that parent and takes its place's again.
    """
    lines = []
    moved: dict[int, int] = {}
    added: set[int] = set()
    orphaned: set[int] = set()
    for n in range(len(result.lines) + 1):
        for copy in (c for c in lost if c.before == n):
            added.add(len(lines))
            lines.append(result.lines[copy.twin].model_copy(update={"parent_index": None}))
            k = n
            while k < len(result.lines) and result.lines[k].line_kind in ("discount", "deposit"):
                orphaned.add(k)
                k += 1
        if n < len(result.lines):
            moved[n] = len(lines)
            lines.append(result.lines[n])
    back = {at: n for n, at in moved.items()}
    for at, line in enumerate(lines):
        n = back.get(at)
        if n is None or line.parent_index is None:
            continue
        # An index outside the answer stays outside it, and is refused as before.
        parent = None if n in orphaned else moved.get(line.parent_index, len(lines))
        lines[at] = line.model_copy(update={"parent_index": parent})
    return ReceiptLines(lines=lines), added
