"""Whether an ingredient is probably at home, guessed from its purchases (21, 5A).

``guess`` is what ``kerp at-home`` checks against a real kitchen: purchases alone. It
passed on 2027-01-02 with the values below. ``answer`` adds what a person said and the
staples, and is what the application uses. Pure: no I/O.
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


@dataclass(frozen=True)
class Said:
    """The latest thing a person said of an ingredient, on ``day``."""

    have: bool  # else out
    day: date
    # A purchase made after it: what was said no longer counts.
    bought_since: bool = False


@dataclass(frozen=True)
class Answer:
    """A guess, or what a person said. ``out`` is a person's word and never a guess."""

    state: State
    reason: str
    out: bool = False
    staple: bool = False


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

    if (gap := _usual_gap(past, today, values)) is not None:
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


def _usual_gap(bought: list[Bought], today: date, values: Values) -> int | None:
    since = today - timedelta(days=values.window_days)
    days = sorted({b.day for b in bought if since <= b.day <= today})
    if len(days) < values.regular_days:
        return None
    return median_high([(b - a).days for a, b in pairwise(days)])


def _seen(
    bought: list[Bought], day: date, today: date, keeps: int | None, values: Values
) -> Answer:
    """Someone saw it on ``day``, so the guess starts again from there."""
    age = (today - day).days
    if (gap := _usual_gap(bought, today, values)) is not None:
        state = _state(age, gap, values.gap_probably, values.gap_maybe)
        return Answer(state, f"Bought about every {_days(gap)}; seen {_ago(age)}")
    if keeps is not None:
        state = _state(age, keeps, values.keep_probably, values.keep_maybe)
        return Answer(state, f"Keeps about {_days(keeps)}; seen {_ago(age)}")
    return Answer("probably" if age == 0 else "unknown", f"Seen {_ago(age)}")


def answer(
    bought: list[Bought],
    today: date,
    *,
    said: Said | None = None,
    staple: bool = False,
    keeps: int | None = None,
    values: Values = VALUES,
) -> Answer:
    """Whether it is at home on ``today``: what a person said, then a staple, then the
    guess. ``keeps`` is the ingredient's own keep time, for one that was seen."""
    if said is not None and not said.bought_since:
        if not said.have:
            age = (today - said.day).days
            return Answer("unlikely", f"Marked out {_ago(age)}", out=True, staple=staple)
        if not staple:
            return _seen(bought, said.day, today, keeps, values)
    if staple:
        return Answer("probably", "Staple", staple=True)
    found = guess(bought, today, values)
    return Answer(found.state, found.reason)
