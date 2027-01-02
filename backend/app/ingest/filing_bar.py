"""The bar a receipt must meet to file itself (22, 2Z). Pure.

Each condition has its own outcome, so a receipt that misses the bar says why.
Nothing files on this yet: the trial only records what the bar would have decided
(``services/filing_trial.py``).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

# Bump it with any change that can turn a yes into a no or the other way round:
# the trial counts only receipts judged under this version, so it starts again.
BAR_VERSION = 1

CONDITIONS = ("store", "date", "total", "flags", "twin")
MAX_AGE = timedelta(days=365)


@dataclass(frozen=True)
class StoreEvidence:
    """What put the receipt at its store. ``None`` of it is a guess by likeness."""

    # Active locations that hold the store number the model read, when the receipt
    # prints that number; empty when it read none or the text doesn't show it.
    number_holders: Collection[str] = ()
    merchant_fits: bool = False
    chosen_by_person: bool = False
    # Another location's number or phone is printed.
    printed_elsewhere: bool = False
    # A phone number that only this location has.
    own_phone: bool = False


@dataclass(frozen=True)
class Reading:
    store_id: str | None  # where the draft purchase was put
    store: StoreEvidence
    day: date | None  # the household day, only when the receipt gave one
    printed_days: Collection[date]
    year_guessed: bool
    uploaded_on: date
    total_printed: bool
    adds_up: bool
    flags: Collection[str]  # on the purchase and on its lines
    twins: int


def _store(reading: Reading) -> str | None:
    """Why the store is not certain, or None when it is."""
    if reading.store_id is None:
        return "no_store"
    evidence = reading.store
    if evidence.chosen_by_person:
        return "printed_elsewhere" if evidence.printed_elsewhere else None
    if reading.store_id not in evidence.number_holders:
        return "phone_only" if evidence.own_phone else "no_store_number"
    if len(evidence.number_holders) > 1:
        return "number_shared"
    return None if evidence.merchant_fits else "merchant_differs"


def _date(reading: Reading) -> str | None:
    if reading.day is None:
        return "no_date"
    if reading.day not in reading.printed_days or reading.year_guessed:
        return "not_printed"
    if reading.day > reading.uploaded_on:
        return "after_upload"
    return "too_old" if reading.day < reading.uploaded_on - MAX_AGE else None


def _total(reading: Reading) -> str | None:
    if not reading.total_printed:
        return "not_printed"
    return None if reading.adds_up else "does_not_add_up"


def judge(reading: Reading) -> dict[str, Any]:
    """Whether the bar was met, with each condition's reason for failing."""
    why = {
        "store": _store(reading),
        "date": _date(reading),
        "total": _total(reading),
        "flags": "flagged" if reading.flags else None,
        "twin": "possible_twin" if reading.twins else None,
    }
    missed = [name for name in CONDITIONS if why[name] is not None]
    return {
        "bar_version": BAR_VERSION,
        "met": not missed,
        "conditions": why,
        # Kept apart, so adding an own phone number to the bar can be judged later.
        "phone_only": missed == ["store"] and why["store"] == "phone_only",
    }
