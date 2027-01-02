"""Whether an ingredient is probably at home, guessed from its purchases (21, 5A).

A trial: nothing in the application uses it. ``kerp at-home`` checks it against a real
kitchen first, and 5A is built only if it is right often enough. The values below are
the ones that test may adjust, once. Staples are not told apart, since nothing says yet
which ingredients they are; they are guessed like the rest. Pure: no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from statistics import median_high
from typing import Literal, get_args

State = Literal["probably", "maybe", "unlikely", "unknown"]
STATES: tuple[State, ...] = get_args(State)


@dataclass(frozen=True)
class Values:
    # How far back purchases say how often something is bought, and how many days of
    # buying it takes to say so.
    window_days: int = 365
    regular_days: int = 3
    # *Probably* and *maybe*, in hundredths of the usual gap between purchases.
    gap_probably: int = 100
    gap_maybe: int = 200
    # The same, in hundredths of the time it keeps, for what is bought less often.
    keep_probably: int = 50
    keep_maybe: int = 100


VALUES = Values()


@dataclass(frozen=True)
class Bought:
    """One day's purchase of an ingredient."""

    day: date
    best_by: date | None = None
    in_fridge: bool = False


@dataclass(frozen=True)
class Guess:
    state: State
    reason: str


def _days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


def _ago(n: int) -> str:
    return "today" if n == 0 else f"{_days(n)} ago"


def _state(age: int, span: int, probably: int, maybe: int) -> State:
    if age * 100 <= span * probably:
        return "probably"
    return "maybe" if age * 100 <= span * maybe else "unlikely"


def guess(bought: list[Bought], today: date, values: Values = VALUES) -> Guess:
    """The state of an ingredient on ``today``, and why, from every purchase of it."""
    past = [b for b in bought if b.day <= today]
    if not past:
        return Guess("unknown", "No purchase for this kitchen")
    last = max(b.day for b in past)
    age = (today - last).days
    # Of several bought that day, the one that keeps longest is the last to go; on equal
    # dates, the one outside the fridge.
    newest = max(
        (b for b in past if b.day == last),
        key=lambda b: (b.best_by or date.min, not b.in_fridge),
    )

    since = today - timedelta(days=values.window_days)
    days = sorted({b.day for b in past if b.day >= since})
    if len(days) >= values.regular_days:
        gap = median_high([(b - a).days for a, b in pairwise(days)])
        state = _state(age, gap, values.gap_probably, values.gap_maybe)
        reason = f"Bought about every {_days(gap)}; last bought {_ago(age)}"
    elif newest.best_by is not None:
        keeps = max((newest.best_by - last).days, 0)
        state = _state(age, keeps, values.keep_probably, values.keep_maybe)
        reason = f"Keeps about {_days(keeps)}; last bought {_ago(age)}"
    else:
        return Guess("unknown", f"No usual gap or keep time; last bought {_ago(age)}")

    if (
        state == "probably"
        and newest.in_fridge
        and newest.best_by is not None
        and newest.best_by < today
    ):
        return Guess("maybe", f"{reason}; past its best-by date in the fridge")
    return Guess(state, reason)
