"""Which questions the weekly review asks, in what order, and when one fades (22, UI-11).
Pure: no I/O. Days are the household's."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

Kind = Literal["identify", "proposal", "pack", "recipe_name"]
KINDS: tuple[Kind, ...] = ("identify", "proposal", "pack", "recipe_name")

A_WEEK = 10  # questions chosen, and how many "Ten more" adds
FADES_AFTER = timedelta(weeks=8)
OFTEN = 2  # days bought in the last year, as on the bridges page (#592)


@dataclass(frozen=True)
class Question:
    """Something waiting on one of the four pages, and what makes it worth asking."""

    kind: Kind
    # What its own page knows it by; see ``weekly_review`` for each kind's.
    subject: str
    title: str
    waiting_since: date
    where: str | None = None  # the store, for a receipt's wording
    bought_days: int = 0
    last_bought: date | None = None
    recipes: int = 0
    settles: int = 1  # the lines, prices and recipes an answer settles
    # Another question whose answer settles this one too.
    answered_by_another: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return self.kind, self.subject

    @property
    def often(self) -> bool:
        return self.bought_days >= OFTEN


def week_of(day: date) -> date:
    """The Monday its week starts on."""
    return day - timedelta(days=day.weekday())


def year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # February 29
        return day.replace(year=day.year - 1, day=28)


def faded(q: Question, asked_on: date | None, today: date) -> bool:
    """Whether it was asked eight weeks ago or more and is still unanswered. One bought
    often or needed by a recipe never fades, and buying it again brings it back."""
    if asked_on is None or q.often or q.recipes:
        return False
    until = asked_on + FADES_AFTER
    if q.last_bought is not None and q.last_bought >= until:
        until = q.last_bought + FADES_AFTER
    return today >= until


def in_order(questions: list[Question]) -> list[Question]:
    """Those that help most first: about something bought often, then by how much an answer
    settles, then the longest waiting. The rest only keeps equals in one order."""
    return sorted(
        questions,
        key=lambda q: (
            not q.often,
            -q.settles,
            q.waiting_since,
            KINDS.index(q.kind),
            q.subject,
        ),
    )


def why(q: Question) -> str | None:
    """Why it is asked, in a few words."""
    if q.often:
        return f"Bought on {q.bought_days} days in the last year"
    if q.recipes:
        return "In 1 recipe" if q.recipes == 1 else f"In {q.recipes} recipes"
    return f"Settles {q.settles} receipt lines" if q.kind == "identify" and q.settles > 1 else None
