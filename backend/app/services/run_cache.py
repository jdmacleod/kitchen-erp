"""Rows loaded once for one piece of work, rather than once per step of it (#672).

Recomputing recipe costs reads the same units, ingredients, products and prices for
every line of every recipe. Inside :func:`run_cache` those reads go through
:func:`once`, which keeps the first answer until the block ends; outside one, every
read goes to the database as it always has.

Only for work that does not change what it reads: nothing here notices a write.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Hashable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

_KEY = "run_cache"


@contextmanager
def run_cache(db: AsyncSession) -> Iterator[dict[Hashable, Any]]:
    """Keep what :func:`once` reads on this session until the block ends. A block
    inside another shares the outer one's."""
    if (outer := db.info.get(_KEY)) is not None:
        yield outer
        return
    kept: dict[Hashable, Any] = {}
    db.info[_KEY] = kept
    try:
        yield kept
    finally:
        del db.info[_KEY]


def kept_by(db: AsyncSession) -> dict[Hashable, Any] | None:
    """What the session's run has kept so far, or None outside one."""
    return db.info.get(_KEY)


async def once[T](db: AsyncSession, key: Hashable, load: Callable[[], Awaitable[T]]) -> T:
    """``load()``, or what it answered earlier in the same run."""
    kept = kept_by(db)
    if kept is None:
        return await load()
    if key not in kept:
        kept[key] = await load()
    return kept[key]
