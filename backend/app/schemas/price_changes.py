"""Price changes since last time (20, 2Y-1). Money and ratios are decimal strings."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.schemas.base import ApiModel, DecimalStr

ListedGroup = Literal["more", "same", "less", "check", "not_compared"]
StoreFilter = Literal["same", "other"]


class ChangePeriod(ApiModel):
    from_: date = Field(serialization_alias="from")
    to: date


class ChangeCounts(ApiModel):
    """Repeat purchases by group. ``alcohol`` counts purchases, left out before pairing."""

    more: int
    same: int
    less: int
    check: int
    not_compared: int
    too_old: int
    alcohol: int


class ChangeTotal(ApiModel):
    effect: DecimalStr
    cost_last_time: DecimalStr
    percent: DecimalStr | None  # "1.92" is 1.92%


class StoreChanges(ApiModel):
    more: int
    same: int
    less: int
    effect: DecimalStr | None  # null whenever the total is


class ByStore(ApiModel):
    same_store: StoreChanges
    other_store: StoreChanges


class ChangeProduct(ApiModel):
    id: uuid.UUID
    name: str
    brand: str | None
    ingredient_id: uuid.UUID
    ingredient_name: str


class ChangeSide(ApiModel):
    """One of the two purchases: all of the product on it, taken together."""

    purchase_id: uuid.UUID
    purchased_at: datetime
    store_name: str
    paid: DecimalStr
    qty: DecimalStr | None  # null when its lines can't be added up
    unit: str | None
    unit_price: DecimalStr | None  # in display_unit
    display_unit: str | None


class RepeatPurchase(ApiModel):
    id: uuid.UUID
    product: ChangeProduct
    group: ListedGroup
    now: ChangeSide
    last: ChangeSide
    effect: DecimalStr | None
    ratio: DecimalStr | None
    same_store: bool
    sale_now: bool
    sale_then: bool


class CpiArea(ApiModel):
    """One area's "food at home" CPI, as BLS published it, and the yardstick from it."""

    name: str  # "the Los Angeles area"
    national: bool
    month: date  # the newest published
    year_change: DecimalStr | None  # percent; null when ``compared_month`` has no figure
    compared_month: date  # the same month a year before
    yardstick: DecimalStr | None  # null whenever the total is, or a month has no figure
    retrieved_at: datetime


class PriceChangesOut(ApiModel):
    period: ChangePeriod
    counts: ChangeCounts
    total: ChangeTotal | None  # null with fewer than ``min_for_totals`` counted
    min_for_totals: int
    by_store: ByStore
    coverage: DecimalStr | None  # a share of 1; null when nothing was spent
    movers: list[RepeatPurchase]
    # The household's own area first, then the US. Null when the CPI is off; empty when
    # nothing has been fetched yet.
    cpi: list[CpiArea] | None


class ChangeQuarter(ApiModel):
    from_: date = Field(serialization_alias="from")
    to: date
    more: int
    same: int
    less: int


class PriceChangeTrend(ApiModel):
    """The last eight calendar quarters, oldest first; the last one is not over yet."""

    quarters: list[ChangeQuarter]
    min_for_bar: int


class LastWeek(ApiModel):
    """The weekly summary's one fact (22, UI-11): what rose most last week, if anything."""

    week: date  # the Monday it started on
    rise: RepeatPurchase | None


class RepeatPurchaseList(ApiModel):
    items: list[RepeatPurchase]
    next_cursor: str | None = None
