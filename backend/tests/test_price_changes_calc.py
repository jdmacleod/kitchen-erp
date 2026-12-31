"""The price changes arithmetic (20, 2Y-1): pure, and property-tested.

Every product, store and price here is invented.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.catalog import price_changes as calc
from app.catalog.alcohol import KEYS, is_alcohol
from app.catalog.standard import standard_list

NOW = datetime(2026, 6, 15, 18, 0, tzinfo=UTC)
START, END = date(2025, 6, 16), date(2026, 6, 15)
HERE, THERE = uuid.uuid4(), uuid.uuid4()


def bought(price: str, qty: str = "1", unit: str = "each", days_ago: int = 0, **kw) -> calc.Bought:
    fields = {
        "product_id": uuid.UUID(int=1),
        "purchase_id": uuid.uuid4(),
        "observation_id": uuid.uuid4(),
        "purchased_at": NOW - timedelta(days=days_ago),
        "store": HERE,
        **kw,
    }
    return calc.Bought(price=Decimal(price), qty=Decimal(qty), unit=unit, **fields)


def pairs(rows, zone=UTC) -> list[calc.Repeat]:
    return calc.repeats(rows, START, END, zone)


def test_the_worked_example():
    oats, peaches, bread = (uuid.UUID(int=n) for n in (1, 2, 3))
    found = pairs(
        [
            bought("4.00", days_ago=30, product_id=oats),
            bought("4.40", product_id=oats),
            bought("1.50", unit="lb", days_ago=30, product_id=peaches),
            bought("3.75", "3", "lb", product_id=peaches),
            bought("3.50", days_ago=30, product_id=bread),
            bought("3.50", product_id=bread),
        ]
    )
    by_product = {r.now.product_id: r for r in found}
    assert (by_product[oats].cost_last_time, by_product[oats].effect) == (4, Decimal("0.4"))
    assert (by_product[peaches].cost_last_time, by_product[peaches].effect) == (
        Decimal("4.5"),
        Decimal("-0.75"),
    )
    assert by_product[bread].effect == 0
    whole = calc.total(found)
    assert (whole.more, whole.same, whole.less) == (1, 1, 1)
    assert (whole.effect, whole.cost_last_time) == (Decimal("-0.35"), 12)
    assert whole.percent is not None and round(whole.percent, 1) == Decimal("-2.9")
    # The ones that moved the total, largest first; no change is no mover.
    assert [r.now.product_id for r in calc.movers(found)] == [peaches, oats]


def test_two_lines_on_one_purchase_are_one_purchase_of_it():
    receipt = uuid.uuid4()
    found = pairs(
        [
            bought("4.00", "1", "lb", days_ago=9),
            bought("4.00", "1", "lb", purchase_id=receipt),
            bought("2.60", "8", "oz", purchase_id=receipt),
        ]
    )
    assert len(found) == 1
    assert found[0].now.qty == Decimal("1.5") and found[0].now.unit == "lb"
    assert found[0].effect == Decimal("0.6")


def test_a_purchase_that_cannot_be_added_up_keeps_its_place():
    mixed = uuid.uuid4()
    found = pairs(
        [
            bought("2.00", unit="lb", days_ago=20),
            bought("2.00", unit="lb", days_ago=10, purchase_id=mixed),
            bought("1.00", "2", "each", days_ago=10, purchase_id=mixed),
            bought("2.10", unit="lb"),
        ]
    )
    # Neither pair reaches past the mixed purchase to an older one.
    assert [r.group for r in found] == ["not_compared", "not_compared"]
    assert found[0].last.purchase_id == mixed and found[1].now.purchase_id == mixed
    assert calc.total(found).counted == 0


def test_five_purchases_give_four_pairs_whatever_order_they_were_entered_in():
    rows = [bought("1.00", days_ago=d) for d in (5, 20, 0, 10, 15)]
    found = pairs(rows)
    gaps = [(NOW - r.now.purchased_at).days for r in found]
    assert gaps == [0, 5, 10, 15]
    assert all((r.now.purchased_at - r.last.purchased_at).days == 5 for r in found)


@pytest.mark.parametrize(
    ("last", "now", "group"),
    [
        (("16.00", "16", "oz"), ("16.00", "1", "lb"), "same"),
        (("1.00", "1", "lb"), ("1.00", "1", "each"), "not_compared"),
        (("1.00", "1", "cup"), ("1.00", "100", "g"), "not_compared"),
        (("1.00", "1", "bunch"), ("1.00", "1", "each"), "not_compared"),
        (("12.00", "1", "dozen"), ("1.10", "1", "each"), "more"),
    ],
)
def test_only_an_exact_conversion_is_compared(last, now, group):
    assert pairs([bought(*last, days_ago=5), bought(*now)])[0].group == group


@pytest.mark.parametrize(
    ("now", "group"),
    [
        ("0.4999", "check"),
        ("0.50", "less"),
        ("0.9799", "less"),
        ("0.98", "same"),
        ("1.02", "same"),
        ("1.0201", "more"),
        ("2.00", "more"),
        ("2.0001", "check"),
    ],
)
@pytest.mark.parametrize("qty", ["1", "3", "0.37"])
def test_a_price_on_a_limit_is_inside_it(now, group, qty):
    """In thirds and ounces too, where a division would not come out even."""
    q = Decimal(qty)
    rows = [bought("1.00", "1", "lb", days_ago=5), bought(str(Decimal(now) * q), qty, "lb")]
    assert pairs(rows)[0].group == group
    ounces = [rows[0], bought(str(Decimal(now) * q), str(q * 16), "oz")]
    assert pairs(ounces)[0].group == group


@pytest.mark.parametrize(
    ("last_on", "group"), [(date(2024, 6, 10), "same"), (date(2024, 6, 9), "too_old")]
)
def test_twenty_four_months_apart_is_compared_and_a_day_more_is_not(last_on, group):
    noon = datetime(2026, 6, 10, 19, 0, tzinfo=UTC)
    last = datetime(last_on.year, last_on.month, last_on.day, 19, 0, tzinfo=UTC)
    rows = [bought("1.00", purchased_at=last), bought("1.00", purchased_at=noon)]
    assert pairs(rows)[0].group == group


def test_dates_are_the_households():
    """03:00 UTC on the 16th is still the evening of the 15th on the west coast."""
    late = bought("1.00", purchased_at=datetime(2026, 6, 16, 3, 0, tzinfo=UTC))
    rows = [bought("1.00", days_ago=30), late]
    assert pairs(rows) == []
    assert len(pairs(rows, ZoneInfo("America/Los_Angeles"))) == 1
    # And the first day of the period begins at the household's midnight.
    early = [
        bought("1.00", days_ago=400),
        bought("1.00", purchased_at=datetime(2025, 6, 16, 3, 0, tzinfo=UTC)),
    ]
    assert len(pairs(early)) == 1
    assert pairs(early, ZoneInfo("America/Los_Angeles")) == []


def test_the_same_day_in_a_shorter_month_is_its_last():
    assert calc.months_before(date(2028, 2, 29), 24) == date(2026, 2, 28)
    assert calc.months_before(date(2026, 1, 31), 2) == date(2025, 11, 30)
    assert calc.months_before(date(2026, 12, 30), 12) == date(2025, 12, 30)


def test_a_quarter_ends_with_the_households_last_evening():
    pacific = ZoneInfo("America/Los_Angeles")
    # 21:00 on 31 March there is already 1 April in UTC.
    late = datetime(2026, 4, 1, 4, 0, tzinfo=UTC)
    rows = [
        bought("1.00", purchased_at=late - timedelta(days=9)),
        bought("2.00", purchased_at=late),
    ]
    today = date(2026, 6, 15)
    found = calc.repeats(rows, calc.quarter_starts(today)[0], today, pacific)
    quarters = calc.by_quarter(found, today, pacific)
    assert [q.start for q in quarters][:2] == [date(2024, 7, 1), date(2024, 10, 1)]
    assert (quarters[-1].start, quarters[-1].end) == (date(2026, 4, 1), date(2026, 6, 30))
    assert len(quarters) == calc.QUARTERS
    assert [(q.end, q.more) for q in quarters if q.more] == [(date(2026, 3, 31), 1)]
    assert [q.start for q in calc.by_quarter(found, today, UTC) if q.more] == [date(2026, 4, 1)]


amounts = st.decimals("0.01", "500", places=2)
rows_of = st.lists(
    st.builds(
        lambda product, price, qty, unit, day, store: bought(
            str(price), str(qty), unit, day, product_id=uuid.UUID(int=product), store=store
        ),
        st.integers(1, 3),
        amounts,
        st.decimals("0.05", "40", places=2),
        st.sampled_from(["lb", "oz", "g", "each", "dozen", "cup"]),
        st.integers(0, 900),
        st.sampled_from([HERE, THERE]),
    ),
    max_size=40,
)


@given(rows_of)
def test_the_groups_and_effects_add_up(rows):
    found = pairs(rows)
    counted = [r for r in found if r.group in calc.COUNTED]
    whole = calc.total(found)
    assert whole.counted == len(counted)
    parts = [calc.total(r for r in found if r.same_store is same) for same in (True, False)]
    assert sum(p.counted for p in parts) == whole.counted
    slack = Decimal("1e-20")  # this test adds at 28 digits
    assert abs(sum((r.effect for r in counted), Decimal(0)) - whole.effect) < slack
    assert abs(sum((p.effect for p in parts), Decimal(0)) - whole.effect) < slack
    for r in counted:
        paid = r.cost_last_time + r.effect
        assert abs(paid - r.now.price) < slack
        assert calc.CHECK_LOW <= r.ratio <= calc.CHECK_HIGH
        assert (r.group == "more") == (r.ratio > calc.SAME_HIGH)
        assert (r.group == "less") == (r.ratio < calc.SAME_LOW)
    # The quarters hold each counted one from their first day on, once.
    today = END
    everything = calc.repeats(rows, calc.quarter_starts(today)[0], today, UTC)
    quarters = calc.by_quarter(everything, today, UTC)
    listed = [r for r in everything if r.group in calc.COUNTED]
    assert sum(q.more + q.same + q.less for q in quarters) == len(listed)
    for q in quarters:
        inside = [r.group for r in listed if q.start <= r.now.purchased_at.date() <= q.end]
        assert (q.more, q.same, q.less) == tuple(inside.count(g) for g in ("more", "same", "less"))
    # Every purchase in the period but a product's first is one repeat purchase.
    assert len({r.now.purchase_id for r in found}) == len(found)


# --- Alcohol -----------------------------------------------------------------


def test_the_reviewed_keys_are_all_in_the_standard_list():
    known = {e.key for e in standard_list().ingredients}
    assert known >= KEYS


@pytest.mark.parametrize("key", ["red-wine-vinegar", "ginger-beer", "vanilla-extract", "mirin"])
def test_a_standard_ingredient_goes_by_its_key(key):
    assert not is_alcohol(key, "red wine")
    assert is_alcohol("red-wine", "anything at all")


@pytest.mark.parametrize(
    "name",
    [
        "Red wine",
        "wine, red",
        "IPAs",
        "Pinot noir",
        "Rosé",
        "hard cider",
        "hard ciders",
        "Stout (dark)",
    ],
)
def test_a_household_drink_is_alcohol(name):
    assert is_alcohol("local.x", name)


@pytest.mark.parametrize(
    "name",
    [
        "red wine vinegar",
        "ginger beer",
        "ginger beers",
        "root beers",
        "cooking wines",
        "vanilla extract",
        "rum cake",
        "beer bread",
        "ginger ale",
        "root beer",
        "apple cider",
        "Shaoxing wine",
        "cooking sherry",
        "non-alcoholic beer",
        "alcohol-free red wine",
        "pork",
        "original",
    ],
)
def test_food_with_a_drink_in_its_name_is_not(name):
    assert not is_alcohol("local.x", name)
