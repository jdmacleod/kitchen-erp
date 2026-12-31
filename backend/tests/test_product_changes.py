"""What counts as news about a product (04, 2N; #588). Pure; every value is invented."""

from __future__ import annotations

import pytest

from app.catalog.product_changes import Held, not_yet_asked, whats_new
from app.catalog.proposals import Candidate, merge


def pack(qty: str, unit: str) -> dict[str, str]:
    return {"qty": qty, "unit": unit}


def news(held: Held, brand_ids: dict | None = None, **found) -> dict:
    fields = merge([Candidate(name, value, "page_data") for name, value in found.items()])
    return whats_new(held, fields, brand_ids or {})


@pytest.mark.parametrize(
    ("held", "found", "is_news"),
    [
        (pack("15", "lb"), pack("6.8", "kg"), False),
        (pack("64", "fl_oz"), pack("1892", "ml"), False),
        (pack("750", "ml"), pack("750.0", "ml"), False),
        # 5% of the larger: 95 against 100 is the same pack, 94.9 is not.
        (pack("100", "g"), pack("95", "g"), False),
        (pack("100", "g"), pack("94.9", "g"), True),
        # "1 each" says less than a bunch, a weight or a volume.
        (pack("1", "bunch"), pack("1", "each"), False),
        (pack("5", "lb"), pack("1", "each"), False),
        (pack("5", "lb"), pack("6", "each"), True),
        (pack("12", "each"), pack("1", "each"), True),
        (pack("1", "bunch"), pack("2", "bunch"), True),
        # Loose wording for fluid ounces, but only of the same number, and only that way round.
        (pack("64", "fl_oz"), pack("64", "oz"), False),
        (pack("64", "fl_oz"), pack("32", "oz"), True),
        (pack("64", "oz"), pack("64", "fl_oz"), True),
        (None, pack("500", "g"), True),
    ],
)
def test_a_pack_is_news_only_when_the_size_differs(held, found, is_news):
    assert ("pack" in news(Held(kind="branded", pack=held), pack=found)) is is_news


@pytest.mark.parametrize(
    ("held", "found", "is_news"),
    [
        ("Millstone", "MILLSTONE", False),
        ("Juniper & Rye", "Juniper and Rye", False),
        ("Larkfield's", "LARKFIELDS", False),
        ("Larkfield", "Millstone", True),
        (None, "Larkfield", True),
        (None, "Organic", False),
    ],
)
def test_a_brand_is_news_only_when_it_names_another(held, found, is_news):
    assert ("brand" in news(Held(kind="branded", brand=held), brand=found)) is is_news


def test_two_spellings_of_one_brand_row_are_one_brand():
    held = Held(kind="branded", brand="Larkfield", brand_id=1)
    assert news(held, {"Lark Field Foods": 1}, brand="Lark Field Foods") == {}
    assert news(held, {"Lark Field Foods": 2}, brand="Lark Field Foods")


@pytest.mark.parametrize(("kind", "is_news"), [("loose", False), ("branded", True)])
def test_the_stores_name_is_no_brand_on_loose_produce(kind, is_news):
    held = Held(kind=kind, store_keys={"juniper market"})
    assert ("brand" in news(held, brand="Juniper Market")) is is_news


def test_pieces_are_news_only_where_accept_could_write_them():
    links = {"count": "5", "name": "link"}
    by_weight = Held(kind="branded", pack=pack("19", "oz"))
    assert news(by_weight, pieces=links) == {"pieces": links}
    assert news(Held(kind="branded", pack=pack("19", "oz"), pack_count=5), pieces=links) == {}
    assert news(Held(kind="branded", pack=pack("5", "each")), pieces=links) == {}
    assert news(Held(kind="branded"), pieces=links) == {}


def test_any_of_the_products_barcodes_is_known_and_a_name_is_never_news():
    held = Held(kind="branded", gtins={"05012345000022", "05012345000039"})
    assert news(held, gtin="05012345000039", title="Another name") == {}
    assert news(held, gtin="05012345000503") == {"gtin": "05012345000503"}


def test_only_what_nobody_was_asked_is_left():
    earlier = merge(
        [
            Candidate("pack", pack("1", "kg"), "manufacturer"),
            Candidate("pack", pack("500", "g"), "page_data"),
            Candidate("brand", "Larkfield", "page_data"),
        ]
    )
    asked = {"pack": pack("1000", "g"), "brand": "LARKFIELD"}
    assert not_yet_asked(asked, [earlier], {}) == {}
    # An alternative was on the page too, so it was asked.
    assert not_yet_asked({"pack": pack("500", "g")}, [earlier], {}) == {}
    assert not_yet_asked({"pack": pack("2", "kg")}, [earlier], {})
