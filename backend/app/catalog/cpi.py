"""The CPI beside the price changes (20, 2Y-2): the arithmetic, pure and in Decimal.

The CPI describes prices in an area; it is never a verdict on the household's own. The
yardstick takes what each counted repeat purchase cost at last time's price and moves it
as "food at home" moved between that item's own two months.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, tzinfo
from decimal import ROUND_HALF_EVEN, Context, Decimal

from app.catalog.price_changes import COUNTED, Repeat, months_before

# A month's index by the first day of the month. A month BLS didn't publish is absent.
Index = Mapping[date, Decimal]

# How far back an unpublished month may borrow from: BLS never published October 2025.
BORROW_MONTHS = 3

_CTX = Context(prec=60, rounding=ROUND_HALF_EVEN)


def value_for(index: Index, month: date) -> Decimal | None:
    """The month's value, or the latest one published in the three months before it."""
    for back in range(BORROW_MONTHS + 1):
        value = index.get(months_before(month, back))
        if value is not None:
            return value
    return None


def yardstick(items: Iterable[Repeat], index: Index, zone: tzinfo) -> Decimal | None:
    """What the counted items would have cost beyond last time's prices, at the CPI's pace.

    None when any of them has no value to use: a part would cover other purchases than
    the total it stands beside.
    """
    out = Decimal(0)
    for r in items:
        if r.group not in COUNTED or r.cost_last_time is None:
            continue
        now = value_for(index, _month(r.now.purchased_at, zone))
        last = value_for(index, _month(r.last.purchased_at, zone))
        if now is None or last is None:
            return None
        moved = _CTX.divide(_CTX.multiply(r.cost_last_time, _CTX.subtract(now, last)), last)
        out = _CTX.add(out, moved)
    return out


def published_change(index: Index) -> tuple[date, Decimal | None]:
    """The newest month and its published change in percent over 12 months, unrounded.

    Never worked out from another month: without the same month a year before there is
    no change. The index holds at least one value.
    """
    newest = max(index)
    before = index.get(months_before(newest, 12))
    if before is None:
        return newest, None
    moved = _CTX.multiply(_CTX.subtract(index[newest], before), Decimal(100))
    return newest, _CTX.divide(moved, before)


def _month(at: datetime, zone: tzinfo) -> date:
    return at.astimezone(zone).date().replace(day=1)
