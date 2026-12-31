"""Price changes since last time (20, 2Y-1): the comparison itself.

Pure: no database and no I/O. ``services/price_changes`` reads what was bought and
hands it over as ``Bought`` rows; this module joins the rows of one product on one
purchase, pairs each purchase of a product with the one before it, and puts each
pair in one group.

It counts and never estimates, so nothing here rounds: the groups are decided by
cross-multiplying, and the amounts are Decimal at a precision far past the stored
figures. The response rounds.
"""

from __future__ import annotations

import calendar
import uuid
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from decimal import ROUND_HALF_EVEN, Context, Decimal
from itertools import pairwise
from typing import Literal, NamedTuple

from app.units import SEED_UNITS, Unit, units_by_code
from app.units.table import BASE_UNIT

# The limits (R7), starting values. Constants, not settings: a page that means
# something different in each household can't be read.
SAME_LOW, SAME_HIGH = Decimal("0.98"), Decimal("1.02")
CHECK_LOW, CHECK_HIGH = Decimal("0.5"), Decimal(2)
LOOK_BACK_MONTHS = 24
PERIOD_MONTHS = 12
MIN_FOR_TOTALS = 30
MOVERS = 10
QUARTERS = 8  # the current one included
MIN_FOR_BAR = 10

Group = Literal["more", "same", "less", "check", "not_compared", "too_old"]
COUNTED: frozenset[Group] = frozenset({"more", "same", "less"})

_CTX = Context(prec=60, rounding=ROUND_HALF_EVEN)
_UNITS: Mapping[str, Unit] = units_by_code(SEED_UNITS)
_ZERO = Decimal(0)


class Bought(NamedTuple):
    """One recorded price: a product's line on a committed purchase.

    A tuple because a request makes one for every line ever bought.
    """

    product_id: uuid.UUID
    purchase_id: uuid.UUID
    observation_id: uuid.UUID
    purchased_at: datetime
    price: Decimal
    qty: Decimal
    unit: str
    store: uuid.UUID  # the same for two purchases exactly when they are at the same store


@dataclass(slots=True)
class ProductPurchase:
    """All of one product on one purchase. ``qty`` is None when its lines can't be added."""

    product_id: uuid.UUID
    purchase_id: uuid.UUID
    purchased_at: datetime
    store: uuid.UUID
    price: Decimal
    qty: Decimal | None
    unit: str
    observation_ids: list[uuid.UUID] = field(default_factory=list)

    @property
    def base_qty(self) -> Decimal | None:
        """The quantity in g, ml, each or bunch."""
        if self.qty is None:
            return None
        return _CTX.multiply(self.qty, _UNITS[self.unit].to_base_factor)

    @property
    def base_unit(self) -> str:
        return BASE_UNIT[_UNITS[self.unit].dimension]

    @property
    def unit_price(self) -> Decimal | None:
        """The price per g, ml, each or bunch, unrounded."""
        qty = self.base_qty
        return None if qty is None else _CTX.divide(self.price, qty)


@dataclass(frozen=True, slots=True)
class Repeat:
    """A purchase of a product (``now``) with the one just before it (``last``)."""

    now: ProductPurchase
    last: ProductPurchase
    group: Group
    cost_last_time: Decimal | None = None  # these three are set when the two compare
    effect: Decimal | None = None
    ratio: Decimal | None = None

    @property
    def same_store(self) -> bool:
        return self.now.store == self.last.store


@dataclass(frozen=True, slots=True)
class Total:
    """What the counted repeat purchases among some add up to."""

    more: int
    same: int
    less: int
    effect: Decimal
    cost_last_time: Decimal

    @property
    def counted(self) -> int:
        return self.more + self.same + self.less

    @property
    def percent(self) -> Decimal | None:
        if self.cost_last_time <= 0:
            return None
        return _CTX.divide(_CTX.multiply(self.effect, Decimal(100)), self.cost_last_time)


@dataclass(frozen=True, slots=True)
class Quarter:
    """The counted repeat purchases of one calendar quarter, by group (2Y-3)."""

    start: date
    end: date
    more: int
    same: int
    less: int


def months_before(day: date, months: int) -> date:
    """The same day ``months`` earlier, or that month's last day when it is shorter."""
    index = day.year * 12 + day.month - 1 - months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def join_lines(rows: Iterable[Bought]) -> list[ProductPurchase]:
    """One entry for each product on each purchase, at total price over total quantity.

    Lines add up in the first line's unit when theirs converts to it exactly.
    Otherwise the purchase keeps its place with no quantity, and so no unit price.
    """
    out: dict[tuple[uuid.UUID, uuid.UUID], ProductPurchase] = {}
    for row in rows:
        key = (row.product_id, row.purchase_id)
        have = out.get(key)
        if have is None:
            out[key] = ProductPurchase(
                product_id=row.product_id,
                purchase_id=row.purchase_id,
                purchased_at=row.purchased_at,
                store=row.store,
                price=row.price,
                qty=row.qty,
                unit=row.unit,
                observation_ids=[row.observation_id],
            )
            continue
        have.price = _CTX.add(have.price, row.price)
        have.observation_ids.append(row.observation_id)
        mine, theirs = _UNITS[have.unit], _UNITS[row.unit]
        if have.qty is None or mine.dimension != theirs.dimension:
            have.qty = None
        elif row.unit == have.unit:
            have.qty = _CTX.add(have.qty, row.qty)
        else:
            added = _CTX.multiply(row.qty, theirs.to_base_factor)
            have.qty = _CTX.add(have.qty, _CTX.divide(added, mine.to_base_factor))
    return list(out.values())


def compare(now: ProductPurchase, last: ProductPurchase) -> Repeat:
    """The pair's group and amounts. Never needs a density, a measure or a pack size."""
    bought, before = now.base_qty, last.base_qty
    if bought is None or before is None or now.base_unit != last.base_unit:
        return Repeat(now, last, "not_compared")
    # ratio = (now.price / bought) / (last.price / before), so a limit L is passed when
    # now.price * before passes L * last.price * bought. No division, so no rounding
    # can move a price that sits exactly on a limit.
    if now.unit == last.unit and now.qty is not None and last.qty is not None:
        bought, before = now.qty, last.qty  # the usual case, with nothing to convert
    top, bottom = _CTX.multiply(now.price, before), _CTX.multiply(last.price, bought)
    cost = _CTX.divide(bottom, before)
    group: Group
    limit = {k: _CTX.multiply(k, bottom) for k in (CHECK_LOW, SAME_LOW, SAME_HIGH, CHECK_HIGH)}
    if top > limit[CHECK_HIGH] or top < limit[CHECK_LOW]:
        group = "check"
    elif limit[SAME_LOW] <= top <= limit[SAME_HIGH]:
        group = "same"
    else:
        group = "more" if top > bottom else "less"
    return Repeat(
        now,
        last,
        group,
        cost_last_time=cost,
        effect=_CTX.subtract(now.price, cost),
        ratio=_CTX.divide(top, bottom),
    )


def repeats(rows: Iterable[Bought], start: date, end: date, zone: tzinfo) -> list[Repeat]:
    """Every repeat purchase whose *now* falls from ``start`` to ``end``, newest first."""
    by_product: dict[uuid.UUID, list[ProductPurchase]] = defaultdict(list)
    for bought in join_lines(rows):
        by_product[bought.product_id].append(bought)
    out: list[Repeat] = []
    for history in by_product.values():
        history.sort(key=lambda p: (p.purchased_at, p.purchase_id))
        for last, now in pairwise(history):
            day = now.purchased_at.astimezone(zone).date()
            if not start <= day <= end:
                continue
            if last.purchased_at.astimezone(zone).date() < months_before(day, LOOK_BACK_MONTHS):
                out.append(Repeat(now, last, "too_old"))
            else:
                out.append(compare(now, last))
    out.sort(key=order_key, reverse=True)
    return out


def order_key(r: Repeat) -> tuple[datetime, uuid.UUID]:
    """Newest first, and settled when one receipt has several: its first price's id."""
    return r.now.purchased_at, r.now.observation_ids[0]


def total(items: Iterable[Repeat]) -> Total:
    """The counted ones among ``items``; the rest add nothing."""
    counts: dict[str, int] = {"more": 0, "same": 0, "less": 0}
    effect = cost = _ZERO
    for r in items:
        if r.group not in COUNTED or r.effect is None or r.cost_last_time is None:
            continue
        counts[r.group] += 1
        effect = _CTX.add(effect, r.effect)
        cost = _CTX.add(cost, r.cost_last_time)
    return Total(effect=effect, cost_last_time=cost, **counts)


def quarter_starts(today: date) -> list[date]:
    """The first days of the last ``QUARTERS`` calendar quarters, oldest first."""
    current = date(today.year, today.month - (today.month - 1) % 3, 1)
    return [months_before(current, 3 * back) for back in reversed(range(QUARTERS))]


def by_quarter(items: Iterable[Repeat], today: date, zone: tzinfo) -> list[Quarter]:
    """Counts for each quarter, by the day of *now*: never dollars, a quarter is too short."""
    starts = quarter_starts(today)
    inside: list[list[Repeat]] = [[] for _ in starts]
    for r in items:
        at = bisect_right(starts, r.now.purchased_at.astimezone(zone).date()) - 1
        if at >= 0:
            inside[at].append(r)
    out = []
    for start, found in zip(starts, inside, strict=True):
        t = total(found)
        after = months_before(start, -3)
        out.append(Quarter(start, after - timedelta(days=1), t.more, t.same, t.less))
    return out


def movers(items: Iterable[Repeat]) -> list[Repeat]:
    """The counted repeat purchases that moved the total most, up or down."""
    moved = [r for r in items if r.group in COUNTED and r.effect]
    moved.sort(key=order_key, reverse=True)  # the newer first between equal effects
    moved.sort(key=lambda r: abs(r.effect or _ZERO), reverse=True)
    return moved[:MOVERS]
