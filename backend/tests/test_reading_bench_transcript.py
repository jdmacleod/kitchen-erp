"""The benchmark's layout scores (#455, R2). Every receipt here is invented."""

from __future__ import annotations

from decimal import Decimal

from app.ingest.lines import ParsedLine
from app.services.reading_bench_transcript import column_rows, items_first

ITEMS = "44112 LARKSPUR TEA 2.99 S\n4041 GALA APPLES 2.95 S\n"
CLOSING = "TAX 0.00\nBALANCE 5.94\nVISA 5.94\n"


def _items(*rows: str) -> list[ParsedLine]:
    return [
        ParsedLine(
            seq=n,
            raw_text=row,
            line_kind="item",
            qty=Decimal("1"),
            unit="each",
            unit_price=None,
            line_total=Decimal("1"),
            parent_seq=None,
            printed_row=row,
        )
        for n, row in enumerate(rows, start=1)
    ]


BOTH = _items(*ITEMS.splitlines())


def test_the_items_come_before_the_payment_block():
    assert items_first(f"MEADOW\n{ITEMS}{CLOSING}", BOTH) is True
    assert items_first(f"{CLOSING}{ITEMS}", BOTH) is False


def test_a_heading_word_without_an_amount_is_no_payment_block():
    assert items_first(f"CREDIT UNION PLAZA\n{ITEMS}{CLOSING}", BOTH) is True


def test_nothing_to_judge_by_is_unknown():
    assert items_first(ITEMS, BOTH) is None
    assert items_first(f"{ITEMS}{CLOSING}", []) is None


def test_price_columns_written_as_rows_are_counted():
    text = (
        "PRICE YOU PAY\n44112 LARKSPUR TEA\nPrice 3.49 You Pay 2.99 $\n"
        "4041 GALA APPLES\nPrice: $2.95 You Pay: $2.95\n"
    )
    assert column_rows(text) == 2
    assert column_rows(ITEMS) == 0
