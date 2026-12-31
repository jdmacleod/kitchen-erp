"""Which part of the suite a test file runs in, so CI can run the parts at once (#607).

``pytest --part 2/4`` collects everything and keeps the second of four parts. Files are
never split, because a file's tests may share a fixture, and the parts are balanced by
how many tests each file has. pytest does the collecting, so a new file needs no listing.
"""

from __future__ import annotations

import re
from collections.abc import Mapping


def read(value: str) -> tuple[int, int]:
    """ "2/4" as (2, 4); anything else is refused, or a part might silently run nothing."""
    found = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", value)
    if found is None or int(found[1]) > int(found[2]):
        raise ValueError(f"--part is N/M with N from 1 to M, like 2/4, not {value!r}")
    return int(found[1]), int(found[2])


def assign(tests: Mapping[str, int], parts: int) -> dict[str, int]:
    """Each file's part, from 1: the largest file first, to the part with the fewest
    tests so far. Every part works this out for itself, so ties break by name."""
    loads = [0] * parts
    out: dict[str, int] = {}
    for file in sorted(tests, key=lambda f: (-tests[f], f)):
        part = loads.index(min(loads))
        loads[part] += tests[file]
        out[file] = part + 1
    return out
