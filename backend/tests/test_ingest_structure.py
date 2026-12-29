"""Line-structure passes (#181).

Every receipt here is invented: item words, amounts and layouts.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.ingest import structure
from app.ingest.lines import reconcile
from app.ingest.schemas import ReceiptLine, ReceiptLines


def _model(*rows: tuple) -> ReceiptLines:
    """What the model answered: (raw_text, kind, total[, parent_index[, qty]])."""
    return ReceiptLines(
        lines=[
            ReceiptLine(
                raw_text=row[0],
                line_kind=row[1],
                line_total=Decimal(row[2]),
                parent_index=row[3] if len(row) > 3 else None,
                qty=Decimal(row[4]) if len(row) > 4 else None,
            )
            for row in rows
        ]
    )


def _passes(*rows: tuple, text: str = "", total: str | None = None):
    return structure.post_passes(
        _model(*rows), text, None if total is None else Decimal(total)
    ).lines


def _by_text(lines):
    return {line.raw_text: line for line in lines}


# --- 1. A count printed before the name -------------------------------------


def test_a_qty_prefix_gives_the_count_and_the_unit_price():
    (line,) = _passes(("3 QTY MOSSGLEN FARFALLE 4.47", "item", "4.47"))
    assert (line.qty, line.unit, line.unit_price, line.line_total) == (
        Decimal("3"),
        "each",
        Decimal("1.49"),
        Decimal("4.47"),
    )
    assert line.flags == ["qty_from_prefix"]


def test_a_qty_prefix_with_two_amounts_takes_the_extended_one():
    # The model took the unit price as the line total.
    (line,) = _passes(("QTY 2 KESTREL SODA 1.15 2.30", "item", "1.15"))
    assert (line.qty, line.unit_price, line.line_total) == (
        Decimal("2"),
        Decimal("1.15"),
        Decimal("2.30"),
    )


def test_a_count_that_does_not_divide_to_the_cent_leaves_the_unit_price_unknown():
    (line,) = _passes(("3 QTY WREN LIMES 1.00", "item", "1.00"))
    assert line.qty == Decimal("3") and line.unit_price is None
    assert line.line_total == Decimal("1.00")


@pytest.mark.parametrize(
    "raw",
    ["1 QTY MOSSGLEN FARFALLE 1.49", "2 X 12OZ HEARTH BEANS 3.10", "QTYMASTER TONGS 6.00"],
)
def test_other_rows_keep_their_reading(raw):
    (line,) = _passes((raw, "item", raw.split()[-1]))
    assert "qty_from_prefix" not in line.flags


# --- 2. A weight or count row that could not be joined ----------------------


def test_an_unjoined_count_row_read_as_a_discount_counts_for_nothing():
    lines = _passes(
        ("BRAMBLE PEARS 6.12", "item", "6.12"),
        ("4 @ 0.65", "discount", "0.65"),  # 2.60 is not 6.12: no join
    )
    row = _by_text(lines)["4 @ 0.65"]
    assert row.line_kind == "item" and row.line_total == Decimal("0")
    assert row.parent_seq is None
    assert {"quantity_line", "no_amount_printed"} <= set(row.flags)
    assert (row.qty, row.unit, row.unit_price) == (Decimal("4"), "each", Decimal("0.65"))


def test_an_unjoined_weight_row_read_at_its_weight_counts_for_nothing():
    lines = _passes(
        ("1.84 lb @ 2.89/lb", "item", "1.84"),
        ("CINDER PLUMS 9.99", "item", "9.99"),
    )
    row = _by_text(lines)["1.84 lb @ 2.89/lb"]
    assert row.line_total == Decimal("0") and "no_amount_printed" in row.flags


def test_a_joinable_count_row_still_joins_its_item():
    lines = _passes(("BRAMBLE PEARS 2.60", "item", "2.60"), ("4 @ 0.65", "discount", "0.65"))
    assert len(lines) == 1 and lines[0].qty == Decimal("4")


# --- 3. An item read as a discount ------------------------------------------


def test_a_sized_product_read_as_a_discount_becomes_an_item_when_it_reconciles():
    lines = _passes(
        ("FENWICK OATS 2.00", "item", "2.00"),
        ("MARSHFIELD JASMINE RICE 20 LB 14.75", "discount", "14.75"),
        total="16.75",
    )
    rice = _by_text(lines)["MARSHFIELD JASMINE RICE 20 LB 14.75"]
    assert rice.line_kind == "item" and rice.parent_seq is None
    assert "kind_from_wording" in rice.flags and "parent_inferred" not in rice.flags


@pytest.mark.parametrize(
    ("raw", "total"),
    [
        ("MEMBER SAVINGS 16 OZ 1.25", "0.75"),  # worded as a saving
        ("TIDEWATER BEANS 16 OZ 1.25-", "0.75"),  # printed negative
        ("TIDEWATER BEANS 1.25", "0.75"),  # no size
    ],
)
def test_a_discount_worded_or_printed_as_one_stays_a_discount(raw, total):
    lines = _passes(("FENWICK OATS 2.00", "item", "2.00"), (raw, "discount", "1.25"), total=total)
    assert _by_text(lines)[raw].line_kind == "discount"


def test_a_sized_discount_stays_when_the_receipt_adds_up_as_read():
    lines = _passes(
        ("FENWICK OATS 2.00", "item", "2.00"),
        ("TIDEWATER BEANS 16 OZ 1.25", "discount", "1.25"),
        total="0.75",
    )
    assert _by_text(lines)["TIDEWATER BEANS 16 OZ 1.25"].line_kind == "discount"


def test_a_product_with_its_tax_letter_read_as_a_discount_becomes_an_item():
    lines = _passes(
        ("FENWICK OATS 2.00", "item", "2.00"),
        ("LANTERN BAY NOODLES 3.40 F", "discount", "3.40"),
        total="5.40",
    )
    line = _by_text(lines)["LANTERN BAY NOODLES 3.40 F"]
    assert line.line_kind == "item" and "kind_from_wording" in line.flags


def test_a_rate_note_read_as_a_discount_counts_for_nothing():
    for raw, rate in (("2@0,45", "0.45"), ("f 3o2 @ 1.25/02", "1.25")):
        lines = _passes(
            ("HARBOUR TEA 0.90 F", "item", "0.90"), (raw, "discount", rate), total="0.90"
        )
        note = _by_text(lines)[raw]
        assert note.line_kind == "item" and note.line_total == 0
        assert "rate_note" in note.flags and note.parent_seq is None


def test_a_discount_worded_as_a_saving_is_not_a_rate_note():
    lines = _passes(
        ("HARBOUR TEA 2.00", "item", "2.00"), ("SAVE 2 @ 0.50", "discount", "0.50"), total="1.50"
    )
    assert _by_text(lines)["SAVE 2 @ 0.50"].line_kind == "discount"


def test_a_saving_already_netted_into_the_price_counts_for_nothing_when_that_adds_up():
    lines = _passes(
        ("WT FENWICK PEARS 1.30 F", "item", "1.30"),
        ("Was $ 2.10/lb YOU SAVED $ .66", "discount", "0.66"),
        ("HARBOUR TEA 2.00", "item", "2.00"),
        total="3.30",
    )
    note = _by_text(lines)["Was $ 2.10/lb YOU SAVED $ .66"]
    assert note.line_total == 0 and "saving_already_netted" in note.flags


def test_a_saving_the_total_needs_is_kept():
    for total in ("2.64", "3.00"):  # adds up as read; or not even without the saving
        lines = _passes(
            ("WT FENWICK PEARS 1.30 F", "item", "1.30"),
            ("Was $ 2.10/lb YOU SAVED $ .66", "discount", "0.66"),
            ("HARBOUR TEA 2.00", "item", "2.00"),
            total=total,
        )
        note = _by_text(lines)["Was $ 2.10/lb YOU SAVED $ .66"]
        assert note.line_total == Decimal("0.66") and "saving_already_netted" not in note.flags


def test_without_a_printed_total_a_discount_is_never_turned():
    lines = _passes(
        ("FENWICK OATS 2.00", "item", "2.00"),
        ("MARSHFIELD JASMINE RICE 20 LB 14.75", "discount", "14.75"),
    )
    assert lines[1].line_kind == "discount"


# --- 4. A net price with its saving subtracted again ------------------------

_LOYALTY = "\n".join(
    [
        "LARKSPUR CHEDDAR 8OZ      3.79 S",
        "Regular Price             4.29",
        "Card Savings              0.50-",
        "TOTAL                     3.79",
    ]
)


def test_a_regular_price_the_model_left_out_is_restored_from_the_text():
    lines = _passes(
        ("LARKSPUR CHEDDAR 8OZ      3.79 S", "item", "3.79"),
        ("Card Savings              0.50-", "discount", "0.50", 0),
        text=_LOYALTY,
    )
    item, saving = lines
    assert item.line_total == Decimal("4.29") and "regular_price_from_text" in item.flags
    assert saving.parent_seq == item.seq
    assert item.line_total - saving.line_total == Decimal("3.79")


def test_a_regular_price_that_does_not_add_up_is_left_alone():
    text = _LOYALTY.replace("4.29", "4.49")
    lines = _passes(
        ("LARKSPUR CHEDDAR 8OZ      3.79 S", "item", "3.79"),
        ("Card Savings              0.50-", "discount", "0.50", 0),
        text=text,
    )
    assert lines[0].line_total == Decimal("3.79") and lines[0].flags == []


# --- 6. Footer sentences read as items --------------------------------------


@pytest.mark.parametrize(
    ("raw", "flagged"),
    [
        ("Earn 2 more visits toward a free pastry", True),
        ("Thank you for shopping with us", True),
        ("FREE TASTING CUP 0.00", False),  # a free item prints its amount
        ("CINDER PLUMS", False),  # a name row
    ],
)
def test_footer_sentences_at_zero_are_flagged_and_kept(raw, flagged):
    (line,) = _passes((raw, "item", "0"))
    assert ("footer_text" in line.flags) is flagged


# --- 7. A tax line read at its base -----------------------------------------


def test_a_tax_line_read_at_its_base_takes_the_amount():
    (line,) = _passes(("SALES TAX 31.40 @ 8.25% = 2.59", "tax", "31.40"))
    assert line.line_total == Decimal("2.59") and line.flags == ["tax_from_rate"]


def test_a_tax_line_read_right_is_left_alone():
    (line,) = _passes(("SALES TAX 31.40 @ 8.25% = 2.59", "tax", "2.59"))
    assert line.line_total == Decimal("2.59") and line.flags == []


# --- 7a. A tax table the model left out ------------------------------------

_TAX_TABLE = """MOSSGLEN CRACKERS          6.20 F
HEARTH CANDLES            12.50 T
SUBTOTAL                  18.70
       6.20 @ 0.000% =     0.00
Tax   12.50 @ 9.500% =     1.19
TOTAL                     19.89
"""


def _tax_lines(lines):
    return [line for line in lines if line.line_kind == "tax"]


def test_a_tax_table_the_model_left_out_is_read_from_the_print():
    lines = _passes(
        ("MOSSGLEN CRACKERS 6.20 F", "item", "6.20"),
        ("HEARTH CANDLES 12.50 T", "item", "12.50"),
        text=_TAX_TABLE,
        total="19.89",
    )
    (tax,) = _tax_lines(lines)  # the 0% row adds no line
    assert tax.line_total == Decimal("1.19")
    assert tax.flags == ["tax_from_print"]
    assert tax.raw_text == "Tax   12.50 @ 9.500% =     1.19"
    assert tax.seq == 3
    assert not reconcile(lines, Decimal("19.89"), None)["mismatch"]


def test_bases_that_miss_an_item_add_no_tax():
    # One item was not read, so the bases come to more than the items: the
    # table is not trusted and the gap stays for review.
    lines = _passes(("HEARTH CANDLES 12.50 T", "item", "12.50"), text=_TAX_TABLE)
    assert _tax_lines(lines) == []


def test_a_row_whose_rate_does_not_give_its_amount_adds_no_tax():
    text = _TAX_TABLE.replace("1.19", "1.91")
    lines = _passes(
        ("MOSSGLEN CRACKERS 6.20 F", "item", "6.20"),
        ("HEARTH CANDLES 12.50 T", "item", "12.50"),
        text=text,
    )
    assert _tax_lines(lines) == []


def test_a_tax_line_already_read_or_a_header_tax_is_left_alone():
    lines = _passes(
        ("MOSSGLEN CRACKERS 6.20 F", "item", "6.20"),
        ("HEARTH CANDLES 12.50 T", "item", "12.50"),
        ("Tax 12.50 @ 9.500% = 1.19", "tax", "1.19"),
        text=_TAX_TABLE,
    )
    assert [line.flags for line in _tax_lines(lines)] == [[]]
    with_header = structure.post_passes(
        _model(
            ("MOSSGLEN CRACKERS 6.20 F", "item", "6.20"),
            ("HEARTH CANDLES 12.50 T", "item", "12.50"),
        ),
        _TAX_TABLE,
        None,
        Decimal("1.19"),
    ).lines
    assert _tax_lines(with_header) == []


@pytest.mark.parametrize("read_as", ["Discount 10.00 @ 10% = 1.00", "MEMBER PRICE CUT"])
def test_a_percentage_saving_is_not_a_tax_row(read_as):
    # The saving's row has the table's shape and its base is the items, but it
    # takes money off: read as a line, or worded as a saving, it adds no tax.
    lines = _passes(
        ("BRIARWOOD SOAP 10.00", "item", "10.00"),
        (read_as, "discount", "1.00", 0),
        text="BRIARWOOD SOAP   10.00\nDiscount 10.00 @ 10% = 1.00\nTOTAL   9.00\n",
        total="9.00",
    )
    assert _tax_lines(lines) == []
    assert not reconcile(lines, Decimal("9.00"), None)["mismatch"]


def test_a_payment_read_as_an_item_does_not_hide_the_tax_table():
    # Before the cash row is cleared, the items come to more than the bases.
    text = "BRIARWOOD SOAP   10.00\nTax 10.00 @ 10% = 1.00\nTOTAL   11.00\nCASH   11.00\n"
    lines = _passes(
        ("BRIARWOOD SOAP 10.00", "item", "10.00"),
        ("CASH 11.00", "item", "11.00"),
        text=text,
        total="11.00",
    )
    (tax,) = _tax_lines(lines)
    assert tax.line_total == Decimal("1.00") and tax.flags == ["tax_from_print"]
    assert not reconcile(lines, Decimal("11.00"), None)["mismatch"]


# --- 8. A saving printed negative, read as an item ---------------------------


def test_an_amount_printed_negative_is_a_saving_on_the_item_above():
    lines = _passes(
        ("2203 NORTHWIND PARKA 39.99 A", "item", "39.99"),
        ("4471 SAVING/2203 8.00- A", "item", "8.00"),
        ("1180 LARCH TEA 4.29", "item", "4.29"),
    )
    parka, saving, tea = lines
    assert (saving.line_kind, saving.line_total, saving.parent_seq) == (
        "discount",
        Decimal("8.00"),
        parka.seq,
    )
    assert saving.qty is None and saving.flags == ["negative_from_text", "parent_inferred"]
    assert tea.line_kind == "item" and "negative_from_text" not in tea.flags


def test_the_receipt_text_shows_the_minus_when_the_line_omits_its_amount():
    # A vision or text reader gave the row without its amount; the scan has it.
    text = "2203 NORTHWIND PARKA   39.99 A\n4471 SAVING/2203   8.00- A\nSUBTOTAL 31.99"
    lines = _passes(
        ("2203 NORTHWIND PARKA", "item", "39.99"),
        ("4471 SAVING/2203", "item", "8.00"),
        text=text,
    )
    assert [(line.line_kind, "negative_from_text" in line.flags) for line in lines] == [
        ("item", False),
        ("discount", True),
    ]


def test_a_saving_proven_by_the_print_is_not_turned_back_into_an_item():
    # Named like a product with a size, and the total would favour an item, but the
    # scan prints it negative.
    text = "SLATE COCOA 400G   6.00\nSLATE COCOA 400G OFFER   2.00-"
    lines = _passes(
        ("SLATE COCOA 400G", "item", "6.00"),
        ("SLATE COCOA 400G OFFER", "item", "2.00"),
        text=text,
        total="8.00",
    )
    assert lines[1].line_kind == "discount" and "kind_from_wording" not in lines[1].flags


@pytest.mark.parametrize(
    ("rows", "text"),
    [
        # Printed positive: an item.
        ((("4471 SAVING/2203 8.00 A", "item", "8.00"),), ""),
        # The scan holds the line's text twice: which row is it?
        ((("MOSS SOAP", "item", "3.00"),), "MOSS SOAP 3.00-\nMOSS SOAP 3.00"),
        # A hyphen in a name is not a minus.
        ((("2-PK WREN CANDLES 6.50", "item", "6.50"),), ""),
    ],
)
def test_an_amount_not_proven_negative_stays_an_item(rows, text):
    (line,) = _passes(*rows, text=text)
    assert line.line_kind == "item" and "negative_from_text" not in line.flags


# --- 9. Loyalty points read as money ----------------------------------------


@pytest.mark.parametrize(
    ("raw", "kind", "amount"),
    [
        ("Spend $40 get 500PTS 500 PTS", "discount", "500"),
        ("POINTS EARNED 60", "discount", "60"),
        ("Bonus 25 points", "item", "25"),
        ("POINTS EARNED", "discount", "100"),  # the count printed in the amount column
        ("LANTERN CLUB POINTS 0.00", "item", "0.00"),  # printed at zero: not a purchase (v6)
    ],
)
def test_a_points_count_counts_for_nothing(raw, kind, amount):
    item, points = _passes(("HARBOR OATS 1KG 5.49", "item", "5.49"), (raw, kind, amount))
    assert (points.line_kind, points.line_total, points.parent_seq) == ("item", Decimal("0"), None)
    assert "points_not_money" in points.flags
    assert item.line_total == Decimal("5.49")


@pytest.mark.parametrize(
    ("raw", "amount"),
    [
        ("POINTS REDEEMED 5.00-", "5.00"),  # money, printed with its cents
        ("REWARD SAVING 3.00", "3.00"),  # no points word
        ("2 PT CRATE 12", "12"),  # PT is not points
        ("POINTS DISCOUNT", "2.50"),  # read with cents: money
        ("POINTS REWARD", "5.00"),  # points redeemed are money off
        ("POINTS REDEEMED 500 PTS", "5"),  # even beside a points count
    ],
)
def test_money_beside_points_wording_is_left_alone(raw, amount):
    _, line = _passes(("HARBOR OATS 1KG 5.49", "item", "5.49"), (raw, "discount", amount))
    assert line.line_kind == "discount" and line.line_total == Decimal(amount)
    assert "points_not_money" not in line.flags


# --- 10. A payment read as an item ------------------------------------------


def test_payment_rows_count_for_nothing_when_the_receipt_then_adds_up():
    lines = _passes(
        ("FERN BREAD 12.50", "item", "12.50"),
        ("COPPER JAM 7.50", "item", "7.50"),
        ("GIFT CARD 15.00", "item", "15.00"),
        ("BAL: 22.40", "item", "22.40"),
        ("CASH 5.00", "item", "5.00"),
        total="20.00",
    )
    by = _by_text(lines)
    for raw in ("GIFT CARD 15.00", "BAL: 22.40", "CASH 5.00"):
        assert (by[raw].line_total, "payment_row" in by[raw].flags) == (Decimal("0"), True)
    assert by["FERN BREAD 12.50"].line_total == Decimal("12.50")


def test_a_bought_gift_card_and_a_payment_word_that_is_bought_stay_items():
    lines = _passes(
        ("LANTERN GIFT CARD ACTIVATED 25.00", "item", "25.00"),
        ("CASH BOX STEEL 9.00", "item", "9.00"),  # zeroing it would break the total
        ("CASHEW MIX 4.00", "item", "4.00"),  # not the word "cash"
        total="38.00",
    )
    assert [line.line_total for line in lines] == [
        Decimal("25.00"),
        Decimal("9.00"),
        Decimal("4.00"),
    ]
    assert not any("payment_row" in line.flags for line in lines)


def test_without_a_printed_total_payment_rows_are_left_as_read():
    (line,) = _passes(("GIFT CARD 15.00", "item", "15.00"))
    assert line.line_total == Decimal("15.00") and "payment_row" not in line.flags


# --- 11. A row of an item read as another item -------------------------------


def test_a_multi_buy_rate_row_is_part_of_the_item_above():
    # No printed total needed: 2 x 8.99 is the proof.
    lines = _passes(
        ("Dune Tomatoes Diced", "item", "17.98"),
        ("2 @ 1/ $8.99", "item", "17.98"),
        ("YOU SAVED $2.00", "discount", "2.00"),
    )
    tomatoes, rate, saving = lines
    assert (rate.line_total, "continuation_row" in rate.flags) == (Decimal("0"), True)
    assert (tomatoes.qty, tomatoes.unit_price, tomatoes.line_total) == (
        Decimal("2"),
        Decimal("8.99"),
        Decimal("17.98"),
    )
    assert "qty_from_line_below" in tomatoes.flags
    assert saving.parent_seq == tomatoes.seq  # the saving follows the item, not the rate row


def test_a_for_how_many_rate_comes_to_the_amount():
    lines = _passes(
        ("(SALE) HOLLOW SOY DRINK", "item", "4.47"), ("690245 2 @2/$4.47", "item", "4.47")
    )
    assert lines[1].line_total == Decimal("0") and lines[0].qty == Decimal("2")


def test_a_name_in_another_script_and_a_code_row_fold_when_the_total_agrees():
    lines = _passes(
        ("WILLOW POMELO", "item", "2.68"),
        ("柚子", "item", "2.68"),
        ("FIR SPARKLING WINE", "item", "19.95"),
        ("00004762", "item", "19.95"),
        ("01500ML", "item", "19.95"),
        total="22.63",
    )
    assert [line.line_total for line in lines] == [
        Decimal("2.68"),
        Decimal("0"),
        Decimal("19.95"),
        Decimal("0"),
        Decimal("0"),
    ]
    assert [("continuation_row" in line.flags) for line in lines] == [
        False,
        True,
        False,
        True,
        True,
    ]


@pytest.mark.parametrize(
    ("rows", "total"),
    [
        # Two rows that name a product are two purchases, even at one price.
        ((("1986 TRAIL PACK", "item", "9.97"), ("1986 TRAIL PACK", "item", "9.97")), "19.94"),
        # A rate row that names its product is a purchase of its own.
        ((("COLA 2 @ $1.00", "item", "2.00"), ("COLA 2 @ $1.00", "item", "2.00")), "4.00"),
        # A code row the total needs stays: two produce codes bought twice.
        ((("4011", "item", "1.29"), ("4011", "item", "1.29")), "2.58"),
    ],
)
def test_rows_that_are_purchases_of_their_own_stay(rows, total):
    lines = _passes(*rows, total=total)
    assert all(line.line_total > 0 for line in lines)
    assert not any("continuation_row" in line.flags for line in lines)


def test_without_a_printed_total_only_a_proven_rate_folds():
    lines = _passes(("WILLOW POMELO", "item", "2.68"), ("柚子", "item", "2.68"))
    assert [line.line_total for line in lines] == [Decimal("2.68"), Decimal("2.68")]


def test_a_rate_that_does_not_come_to_the_amount_is_not_a_row_of_it():
    # 2 x 2.50 is not 6.00. (A bare quantity row is the quantity passes' to judge.)
    lines = _passes(("RYE LOAF", "item", "6.00"), ("2 @ $2.50", "item", "6.00"))
    assert not any("continuation_row" in line.flags for line in lines)


# --- 5. Rows the model skipped ---------------------------------------------

_SKIPPED_TEXT = """JUNIPER MARKET
1200 W HARBOUR RD
TEL (555) 555-0142
FENWICK OATS 2.00 F
LANTERN BAY NOODLES 3.40 F
HARBOUR TEA 1.15 F
TIDEWATER BEANS 1.25 F
STORE #12 TERM 3
SUBTOTAL 7.80
TAX 0.00
TOTAL 7.80
VISA 7.80"""


def _skipped(*read, total="7.80"):
    model = _model(*read)
    return structure.post_passes(model, _SKIPPED_TEXT, Decimal(total))


def test_a_priced_row_the_model_left_out_is_listed():
    passes = _skipped(
        ("FENWICK OATS 2.00 F", "item", "2.00"),
        ("LANTERN BAY NOODLES 3.40 F", "item", "3.40"),
        ("TIDEWATER BEANS 1.25 F", "item", "1.25"),
        ("TAX 0.00", "tax", "0.00"),
    )
    assert passes.unread_rows == ["HARBOUR TEA 1.15 F"]
    assert len(passes.lines) == 4  # nothing is added for it


def test_a_row_whose_decimal_point_was_lost_is_listed_by_its_tax_letter():
    text = _SKIPPED_TEXT.replace("HARBOUR TEA 1.15 F", "HARBOUR TEA 115 F")
    model = _model(
        ("FENWICK OATS 2.00 F", "item", "2.00"),
        ("LANTERN BAY NOODLES 3.40 F", "item", "3.40"),
        ("TIDEWATER BEANS 1.25 F", "item", "1.25"),
        ("TAX 0.00", "tax", "0.00"),
    )
    assert structure.post_passes(model, text, Decimal("7.80")).unread_rows == ["HARBOUR TEA 115 F"]


def test_header_total_and_payment_rows_are_never_listed():
    passes = _skipped(
        ("FENWICK OATS 2.00 F", "item", "2.00"),
        ("LANTERN BAY NOODLES 3.40 F", "item", "3.40"),
        ("HARBOUR TEA 1.15 F", "item", "1.15"),
        ("TIDEWATER BEANS 1.25 F", "item", "1.25"),
        ("TAX 0.00", "tax", "0.00"),
    )
    assert passes.unread_rows == []


def test_a_payment_row_printing_the_total_before_another_amount_is_never_listed():
    # The total is the row's first amount; the last is the cash back, 0.00.
    text = _SKIPPED_TEXT.replace("STORE #12 TERM 3", "PURCHASE 7.80 CASHBACK 0.00")
    model = _model(
        ("FENWICK OATS 2.00 F", "item", "2.00"),
        ("LANTERN BAY NOODLES 3.40 F", "item", "3.40"),
        ("HARBOUR TEA 1.15 F", "item", "1.15"),
        ("TIDEWATER BEANS 1.25 F", "item", "1.25"),
        ("TAX 0.00", "tax", "0.00"),
    )
    assert structure.post_passes(model, text, Decimal("7.80")).unread_rows == []


# --- 10, again. A balance read as the tax -------------------------------------


def test_a_balance_read_as_the_tax_counts_for_nothing():
    # A receipt with no tax line: the model took the balance due for one.
    lines = _passes(
        ("WILLOW CRACKERS 3.40", "item", "3.40"),
        ("FERN BREAD 5.60", "item", "5.60"),
        ("Balance to pay 9.00", "tax", "9.00"),
        total="9.00",
    )
    balance = _by_text(lines)["Balance to pay 9.00"]
    assert (balance.line_total, "payment_row" in balance.flags) == (Decimal("0"), True)


def test_a_tax_line_is_never_taken_for_a_payment():
    # "TAX PAID" names a payment word, but it is the tax and the total needs it.
    lines = _passes(
        ("WILLOW CRACKERS 3.40", "item", "3.40"),
        ("TAX PAID 0.30", "tax", "0.30"),
        total="3.70",
    )
    assert _by_text(lines)["TAX PAID 0.30"].line_total == Decimal("0.30")


# --- 14. A deposit's rate row, and the deposits' total ------------------------


def test_a_deposit_rate_row_and_the_deposit_total_count_for_nothing():
    lines = _passes(
        ("T MARSH CIDER 6 PK 8.49", "item", "8.49"),
        ("T Can Deposit 0.30", "deposit", "0.30", 0),
        ("6 @ 0.05", "deposit", "0.30", 0),
        ("HARBOR TONIC 2.19", "item", "2.19"),
        ("T Can Deposit 0.05", "deposit", "0.05", 3),
        ("Total Can Deposit 0.35", "deposit", "0.35"),
        total="11.03",
    )
    by = _by_text(lines)
    assert by["6 @ 0.05"].line_total == Decimal("0")
    assert "deposit_rate_row" in by["6 @ 0.05"].flags
    assert by["Total Can Deposit 0.35"].line_total == Decimal("0")
    assert "deposit_total" in by["Total Can Deposit 0.35"].flags
    assert sum(line.line_total for line in lines if line.line_kind == "deposit") == Decimal("0.35")


def test_deposits_the_arithmetic_does_not_prove_are_left_as_read():
    lines = _passes(
        ("T MARSH CIDER 6 PK 8.49", "item", "8.49"),
        ("T Can Deposit 0.30", "deposit", "0.30", 0),
        ("4 @ 0.05", "deposit", "0.20", 0),  # comes to another amount
        ("Total Can Deposit 0.60", "deposit", "0.60"),  # not the sum of the others
    )
    assert [line.line_total for line in lines if line.line_kind == "deposit"] == [
        Decimal("0.30"),
        Decimal("0.20"),
        Decimal("0.60"),
    ]


def test_a_lone_deposit_total_is_the_deposit():
    # With no other deposit read, the total line is the only record of it.
    (_, deposit) = _passes(
        ("T MARSH CIDER 6 PK 8.49", "item", "8.49"),
        ("Total Can Deposit 0.30", "deposit", "0.30"),
    )
    assert deposit.line_total == Decimal("0.30")


# --- 15. A count row the model left out --------------------------------------

_COUNT_TEXT = """\
HEATH PLUMS EACH 2.37
3 @ 0.79

COPPER JAM 4.10
2 @ 1.99
"""


def test_an_item_takes_the_count_printed_beneath_it():
    lines = _passes(
        ("HEATH PLUMS EACH 2.37", "item", "2.37", None, "1"),
        ("COPPER JAM 4.10", "item", "4.10", None, "1"),
        text=_COUNT_TEXT,
    )
    by = _by_text(lines)
    plums = by["HEATH PLUMS EACH 2.37"]
    assert (plums.qty, plums.unit, plums.unit_price, plums.line_total) == (
        Decimal("3"),
        "each",
        Decimal("0.79"),
        Decimal("2.37"),
    )
    assert "qty_from_text" in plums.flags
    # 2 @ 1.99 is 3.98, not the jam's 4.10: left as read.
    jam = by["COPPER JAM 4.10"]
    assert (jam.qty, jam.flags) == (Decimal("1"), [])


# A till that prints the weight first, with its tare: net, then gross in brackets.
_WEIGHT_ABOVE_TEXT = """\
COPPER JAM 4.10 F
1.24 (1.25) lb @ 2.99 /lb
WT PLUMS HEATH 3.71 F
0.38 (0.39) lb @ 1.79 /lb
WT BEETS GOLD 0.68 F
"""


def test_an_item_takes_the_weight_printed_above_it():
    lines = _passes(
        ("COPPER JAM 4.10 F", "item", "4.10"),
        ("WT PLUMS HEATH 3.71 F", "item", "3.71"),
        ("WT BEETS GOLD 0.68 F", "item", "0.68"),
        text=_WEIGHT_ABOVE_TEXT,
    )
    by = _by_text(lines)
    plums, beets = by["WT PLUMS HEATH 3.71 F"], by["WT BEETS GOLD 0.68 F"]
    assert (plums.qty, plums.unit, plums.unit_price, plums.line_total) == (
        Decimal("1.24"),
        "lb",
        Decimal("2.99"),
        Decimal("3.71"),
    )
    assert (beets.qty, beets.unit, beets.unit_price) == (Decimal("0.38"), "lb", Decimal("1.79"))
    assert "qty_from_text" in plums.flags and "qty_from_text" in beets.flags
    # The plums' weight is printed beneath the jam, but 1.24 lb at 2.99 is not 4.10.
    jam = by["COPPER JAM 4.10 F"]
    assert (jam.qty, jam.flags) == (Decimal("1"), [])


def test_a_weight_row_both_neighbours_fit_is_left_alone():
    text = "HEATH PLUMS 2.37\n3 @ 0.79\nCOPPER JAM 2.37\n"
    lines = _passes(
        ("HEATH PLUMS 2.37", "item", "2.37"),
        ("COPPER JAM 2.37", "item", "2.37"),
        text=text,
    )
    # The plums take it, being first; the jam may not take it again.
    plums, jam = lines
    assert plums.qty == Decimal("3") and "qty_from_text" in plums.flags
    assert (jam.qty, jam.flags) == (Decimal("1"), [])


# --- 15. A donation added at the till, read as a discount -------------------------


def test_a_donation_read_as_a_discount_is_paid_when_it_reconciles():
    lines = _passes(
        ("KESTREL PORK SHOULDER 24.60 F", "item", "24.60"),
        ("STORE DONATION 0.40", "discount", "0.40", 0),
        total="25.00",
    )
    donation = _by_text(lines)["STORE DONATION 0.40"]
    assert (donation.line_kind, donation.parent_seq) == ("fee", None)
    assert donation.flags == ["donation_paid"]
    assert reconcile(lines, Decimal("25.00"), None)["mismatch"] is False


def test_a_donation_stays_a_discount_when_the_receipt_adds_up_as_read():
    lines = _passes(
        ("KESTREL PORK SHOULDER 24.60 F", "item", "24.60"),
        ("ROUND UP FOR CHARITY 0.40", "discount", "0.40", 0),
        total="24.20",
    )
    assert _by_text(lines)["ROUND UP FOR CHARITY 0.40"].line_kind == "discount"
    # Without a printed total there is nothing to prove it by.
    lines = _passes(
        ("KESTREL PORK SHOULDER 24.60 F", "item", "24.60"),
        ("STORE DONATION 0.40", "discount", "0.40", 0),
    )
    assert _by_text(lines)["STORE DONATION 0.40"].line_kind == "discount"


def test_a_donation_read_as_an_item_is_paid_without_a_total():
    lines = _passes(
        ("KESTREL PORK SHOULDER 24.60 F", "item", "24.60"),
        ("ROUND UP FOR CHARITY 0.40", "item", "0.40"),
    )
    donation = _by_text(lines)["ROUND UP FOR CHARITY 0.40"]
    assert (donation.line_kind, donation.line_total) == ("fee", Decimal("0.40"))
    assert donation.flags == ["donation_paid"]


# --- A line read from a row with no amount takes the row below ----------------


def test_a_heading_read_with_the_amount_below_it_takes_that_row():
    text = (
        "Bakery\nCINDER FLOUR 2.50 F\nGeneral\nCharity Round Up 0.40\nSUBTOTAL 2.90\nTOTAL 2.90\n"
    )
    lines = _passes(
        ("CINDER FLOUR 2.50 F", "item", "2.50"),
        ("General", "item", "0.40"),
        text=text,
        total="2.90",
    )
    donation = lines[1]
    assert donation.raw_text == "General Charity Round Up 0.40"
    assert donation.printed_row == "Charity Round Up 0.40"
    assert (donation.line_kind, donation.line_total) == ("fee", Decimal("0.40"))
    assert donation.flags == ["joined_row_below", "donation_paid"]


def test_a_name_wrapped_onto_a_second_row_is_joined():
    text = "HEATH ORGANIC\nSTONE GROUND OATS 4.25 F\nTOTAL 4.25\n"
    lines = _passes(("HEATH ORGANIC", "item", "4.25"), text=text, total="4.25")
    assert lines[0].raw_text == "HEATH ORGANIC STONE GROUND OATS 4.25 F"
    assert lines[0].flags == ["joined_row_below"]


@pytest.mark.parametrize(
    "text",
    [
        # The row below prints another amount.
        "General\nCharity Round Up 0.50\nTOTAL 0.40\n",
        # The row below is a weight: merge_quantity_lines joins that.
        "General\n0.50 lb @ 0.80 /lb 0.40\nTOTAL 0.40\n",
        # The line's own row prints an amount.
        "General 0.40\nCharity Round Up 0.40\nTOTAL 0.40\n",
    ],
)
def test_a_line_is_not_joined_to_a_row_below_that_does_not_prove_it(text):
    lines = _passes(("General", "item", "0.40"), text=text, total="0.40")
    assert "joined_row_below" not in lines[0].flags
    assert lines[0].raw_text.startswith("General")


def test_a_row_below_another_line_read_is_not_taken_again():
    text = "General\nCharity Round Up 0.40\nTOTAL 0.80\n"
    lines = _passes(
        ("General", "item", "0.40"),
        ("Charity Round Up 0.40", "fee", "0.40"),
        text=text,
        total="0.80",
    )
    assert lines[0].raw_text == "General"


# --- A department heading read as an item (#455) --------------------------------

_HEADED = (
    "PRODUCE\n4041 GALA APPLES 2.95 S\nBAKERY\nCINDER LOAF 4.25 F\nClub Savings -0.50\nTOTAL 6.70\n"
)


def _headed(heading: str, amount: str, *, text: str = _HEADED, total: str | None = "6.70"):
    return _passes(
        ("GALA APPLES", "item", "2.95"),
        (heading, "item", amount),
        ("CINDER LOAF", "item", "4.25"),
        ("Club Savings -0.50", "discount", "0.50", 2),
        text=text,
        total=total,
    )


def test_a_heading_at_the_receipts_saving_counts_for_nothing():
    lines = _headed("BAKERY", "0.50")
    heading = _by_text(lines)["BAKERY"]
    assert (heading.line_kind, heading.line_total) == ("item", Decimal("0"))
    assert "department_heading" in heading.flags
    assert _by_text(lines)["CINDER LOAF"].line_total == Decimal("4.25")


@pytest.mark.parametrize("total", ["6.70", None])
def test_a_heading_at_zero_is_flagged_with_or_without_a_total(total):
    assert "department_heading" in _by_text(_headed("BAKERY", "0", total=total))["BAKERY"].flags


def test_a_heading_keeps_an_amount_nothing_disproves():
    # The receipt adds up with it, or prints no total to check against.
    for total in ("7.20", None):
        heading = _by_text(_headed("BAKERY", "0.50", total=total))["BAKERY"]
        assert heading.line_total == Decimal("0.50")
        assert "department_heading" not in heading.flags


@pytest.mark.parametrize(
    ("name", "text"),
    [
        # Its row prints the amount; it is two words; its weight is on the row below.
        ("PLUMS", "PLUMS 0.00 F\nTOTAL 4.25\n"),
        ("CINDER PLUMS", "CINDER PLUMS\nTOTAL 4.25\n"),
        ("PLUMS", "PLUMS\n0.50 lb @ 0.80 /lb 0.40\nTOTAL 4.65\n"),
        # The same, past what a till prints between an item and its weight.
        ("PLUMS", "PLUMS\nManual Weight\n0.50 lb @ 0.80 /lb 0.40\nTOTAL 4.65\n"),
        ("PLUMS", "PLUMS\nRegular Price 0.60\n0.50 lb @ 0.80 /lb 0.40\nTOTAL 4.65\n"),
        # No row of the scan holds it.
        ("PLUMS", "CINDER LOAF 4.25 F\nTOTAL 4.25\n"),
    ],
)
def test_an_item_is_not_a_heading(name, text):
    lines = _passes((name, "item", "0"), text=text, total="4.25")
    assert "department_heading" not in lines[0].flags


# --- A free-item coupon read as an item ----------------------------------------

_FREE_ROWS = (
    ("CINDER PLUMS 3.00 F", "item", "3.00"),
    ("SC SAVED YOU 0.50", "discount", "0.50", 0),
    ("HEATH SAUSAGE 0.00 F", "item", "0.00"),
    ("SC FREE Heath Sausage 4.25", "item", "4.25"),
)
_FREE_TEXT = "\n".join(row[0] for row in _FREE_ROWS) + "\nTOTAL SAVINGS 4.75\n"


def test_a_free_row_the_savings_total_lacks_is_a_saving_on_the_item_above():
    # The till prints what was paid on each row; every saving is already in it.
    lines = _passes(*_FREE_ROWS, text=_FREE_TEXT, total="3.00")
    by = _by_text(lines)
    coupon = by["SC FREE Heath Sausage 4.25"]
    assert coupon.line_kind == "discount"
    assert coupon.parent_seq == by["HEATH SAUSAGE 0.00 F"].seq
    assert coupon.flags == ["free_item_coupon", "saving_in_price_by_total"]
    assert reconcile(lines, Decimal("3.00"), None)["mismatch"] is False


def test_a_product_that_says_free_stays_an_item():
    rows = (*_FREE_ROWS[:2], ("SUGAR FREE GUM 1.25 F", "item", "1.25"))
    text = "\n".join(row[0] for row in rows) + "\nTOTAL SAVINGS 0.50\n"
    lines = _passes(*rows, text=text, total="4.25")
    assert _by_text(lines)["SUGAR FREE GUM 1.25 F"].line_kind == "item"
    # Nor when its price is the saving the model left out, on a receipt that adds up.
    rows = (("CINDER PLUMS 3.00 F", "item", "3.00"), ("SUGAR FREE GUM 1.25 F", "item", "1.25"))
    text = "\n".join(row[0] for row in rows) + "\nTOTAL SAVINGS 1.25\n"
    lines = _passes(*rows, text=text, total="4.25")
    assert _by_text(lines)["SUGAR FREE GUM 1.25 F"].line_kind == "item"
    # Nor without a printed savings total, or a printed total, to prove it by.
    lines = _passes(*_FREE_ROWS, text=_FREE_TEXT.replace("TOTAL SAVINGS 4.75\n", ""), total="3.00")
    assert _by_text(lines)["SC FREE Heath Sausage 4.25"].line_kind == "item"
    lines = _passes(*_FREE_ROWS, text=_FREE_TEXT)
    assert _by_text(lines)["SC FREE Heath Sausage 4.25"].line_kind == "item"
