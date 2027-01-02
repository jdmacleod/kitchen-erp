"""Savings summaries read as savings, and a real coupon among notices (issue 663).

Every name and amount is invented.
"""

from __future__ import annotations

from decimal import Decimal

from app.ingest import structure
from app.ingest.lines import PRICE_FLAGS
from app.ingest.savings_summary import SUMMARY_FLAG
from app.ingest.schemas import ReceiptLine, ReceiptLines

SUMMARY = ("VERIFIED TOTAL SAVINGS 1.20", "discount", "1.20")
ITEMS = (
    ("MEADOW TORTILLAS 2.99 F", "item", "2.99"),
    ("CLUB SAVED YOU 0.50", "discount", "0.50"),
    ("RIVERBEND YOGURT 5.79 F", "item", "5.79"),
    ("CLUB SAVED YOU 0.70", "discount", "0.70"),
)
COUPON = ("STORE COUPON 0.75-B", "discount", "0.75")


def _read(rows, total: str, *extra: str):
    model = ReceiptLines(
        lines=[
            ReceiptLine(raw_text=text, line_kind=kind, line_total=Decimal(amount))
            for text, kind, amount in rows
        ]
    )
    text = "\n".join([row[0] for row in rows] + [f"BALANCE {total}", *extra])
    return structure.post_passes(model, text, Decimal(total)).lines


def _money(lines):
    return sum(
        (-x.line_total if x.line_kind == "discount" else x.line_total for x in lines), Decimal("0")
    )


def test_a_savings_total_read_as_a_saving_counts_for_nothing():
    lines = _read((SUMMARY, *ITEMS), "8.78")
    assert (lines[0].line_kind, lines[0].line_total) == ("item", Decimal("0"))
    assert lines[0].flags == ["savings_summary"] and lines[0].in_price_amount is None
    assert [x.in_price_amount for x in lines if x.line_kind == "discount"] == [
        Decimal("0.50"),
        Decimal("0.70"),
    ]
    assert _money(lines) == Decimal("8.78")


def test_the_same_when_the_savings_do_come_off():
    lines = _read((SUMMARY, *ITEMS), "7.58")
    assert lines[0].flags == ["savings_summary"]
    assert _money(lines) == Decimal("7.58")


def test_a_savings_total_the_other_savings_do_not_come_to_stays():
    summary = ("VERIFIED TOTAL SAVINGS 1.30", "discount", "1.30")
    lines = _read((summary, *ITEMS), "8.78")
    assert lines[0].line_kind == "discount" and lines[0].line_total == Decimal("1.30")


def test_a_saving_not_worded_as_a_total_stays():
    saving = ("YOU SAVED 1.20", "discount", "1.20")
    assert _read((saving, *ITEMS), "7.00")[0].line_kind == "discount"


def test_one_other_saving_of_the_same_amount_proves_nothing():
    summary = ("TOTAL SAVINGS 0.50", "discount", "0.50")
    assert _read((summary, *ITEMS[:2]), "2.00")[0].line_kind == "discount"


def test_a_receipt_that_adds_up_keeps_its_rows():
    lines = _read((SUMMARY, *ITEMS), "6.38")
    assert lines[0].line_total == Decimal("1.20")


def test_a_coupon_printed_negative_still_comes_off_among_notices():
    lines = _read((*ITEMS, COUPON), "8.03", "TOTAL SAVINGS 1.95")
    savings = [x for x in lines if x.line_kind == "discount"]
    assert [(x.line_total, x.in_price_amount) for x in savings] == [
        (Decimal("0"), Decimal("0.50")),
        (Decimal("0"), Decimal("0.70")),
        (Decimal("0.75"), None),
    ]
    assert _money(lines) == Decimal("8.03")


def test_a_coupon_printed_as_a_code_counts_towards_the_printed_savings():
    lines = _read((*ITEMS, ("993004 / 0.75-", "discount", "0.75")), "8.03", "TOTAL SAVINGS 1.95")
    assert (lines[4].line_total, lines[4].in_price_amount) == (Decimal("0.75"), None)
    assert _money(lines) == Decimal("8.03")


def test_a_corrected_amount_clears_the_summary_flag():
    assert SUMMARY_FLAG in PRICE_FLAGS  # both edit paths clear these


def test_a_free_item_read_as_a_saving_counts_with_the_others():
    free = ("FREE RYE LOAF 3.50", "discount", "3.50")
    lines = _read((*ITEMS, free), "8.78", "TOTAL SAVINGS 4.70")
    assert lines[4].in_price_amount == Decimal("3.50")
    assert _money(lines) == Decimal("8.78")


def _with_an_unread_row(savings_total: str):
    rows = (*ITEMS, COUPON)
    model = ReceiptLines(
        lines=[
            ReceiptLine(raw_text=text, line_kind=kind, line_total=Decimal(amount))
            for text, kind, amount in rows
        ]
    )
    printed = [row[0] for row in rows]
    printed.insert(3, "ECPN GOLDEN LARK 1.35")
    text = "\n".join([*printed, "BALANCE 8.03", f"TOTAL SAVINGS {savings_total}"])
    return structure.post_passes(model, text, Decimal("8.03"))


def test_a_saving_row_not_read_can_be_what_the_savings_fall_short_by():
    passes = _with_an_unread_row("3.30")
    assert passes.unread_rows == ["ECPN GOLDEN LARK 1.35"]
    assert _money(passes.lines) == Decimal("8.03")


def test_an_unread_row_of_another_amount_explains_nothing():
    assert all(x.in_price_amount is None for x in _with_an_unread_row("3.95").lines)


def test_the_coupon_rule_waits_for_a_printed_savings_total_that_agrees():
    lines = _read((*ITEMS, COUPON), "8.03", "TOTAL SAVINGS 2.95")
    assert all(x.in_price_amount is None for x in lines)


def test_savings_all_printed_negative_are_left_to_come_off():
    rows = (ITEMS[0], ("CLUB SAVINGS 0.50-", "discount", "0.50"), ITEMS[2], COUPON)
    lines = _read(rows, "6.00")
    assert all(x.in_price_amount is None for x in lines)
