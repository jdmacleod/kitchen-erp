"""How long a recipe takes, from the words its file uses. Pure; never guesses."""

from __future__ import annotations

import re

_PART = re.compile(
    r"(?P<low>\d+)(?:\s*(?:-|–|to)\s*(?P<high>\d+))?\s*"
    r"(?P<unit>hours?|hrs?|h|minutes?|mins?|m)\b"
)
_JOIN = re.compile(r"[\s,]*(?:and)?[\s,]*")


def _one(text: str) -> int | None:
    at, total = 0, 0
    text = text.strip().lower()
    while at < len(text):
        found = _PART.match(text, at)
        if found is None:
            return None
        n = int(found["high"] or found["low"])
        total += n * 60 if found["unit"].startswith("h") else n
        joined = _JOIN.match(text, found.end())
        at = joined.end() if joined else found.end()
    return total or None


def minutes(text: str | None) -> int | None:
    """ "1 hour 20 minutes" is 80, a range its longer end, and "prep: 10 min, cook: 25 min"
    the sum. Words it can't read whole are None, so a filter can say it can't tell."""
    if not text:
        return None
    if ":" not in text:
        return _one(text)
    total = 0
    for part in re.split(r",\s*(?=[^,:]+:)", text):
        _, _, said = part.partition(":")
        found = _one(said)
        if found is None:
            return None
        total += found
    return total or None
