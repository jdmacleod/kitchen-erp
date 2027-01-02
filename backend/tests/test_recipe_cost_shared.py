"""A recompute reads what its recipes share once, not once per line (#672).

Every recipe, vendor and product is invented. Prices: a 1 kg bag of barley at $4.00
is $0.004 per g, so 100 g is $0.40.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app.core.db import get_sessionmaker
from app.models import PriceObservation
from app.services import recipe_cost_triggers, recipe_costing, run_cache
from app.services.units import load_units
from tests.pricebook_helpers import make_product, shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_recipe_costing import cost, indexed, market

TABLES = ("unit", "ingredient", "product", "offer_applicable", "offer_applicable_all")


@contextmanager
def reads() -> Iterator[Counter[str]]:
    """How often each shared table was read, by the first table of its FROM."""
    seen: Counter[str] = Counter()

    def count(_conn, _cursor, statement, *_rest):
        words = statement.split()
        if words[0] == "SELECT" and "FROM" in words:
            seen[words[words.index("FROM") + 1]] += 1

    event.listen(Engine, "before_cursor_execute", count)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", count)


async def _recipes(client: httpx.AsyncClient, repo: TempRepo, n: int) -> list[uuid.UUID]:
    loc = await market(client)
    for name, price in (("Barley", "4.00"), ("Carrot", "2.00")):
        bag = await make_product(client, name, f"{name} bag", pack_qty="1", pack_unit="kg")
        await shelf(client, bag["id"], loc["id"], price)
    made = []
    for i in range(n):
        step = f"Simmer @barley{{100%g}} and @carrot{{{i + 1}%g}}."
        text = f"---\ntitle: Harbor pot {i}\n---\n\n{step}\n"
        made.append(await indexed(client, repo, f"harbor-pot-{i}.cook", text))
    return [uuid.UUID(r["id"]) for r in made]


async def _recompute(ids: list[uuid.UUID]) -> Counter[str]:
    async with get_sessionmaker()() as db:
        with reads() as seen:
            done = await recipe_cost_triggers.after_recipes_changed(db, ids, commit=True)
        assert (done.recipes_ok, done.recipes_failed) == (len(ids), 0)
    return seen


async def test_more_recipes_read_the_shared_rows_no_more_often(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    ids = await _recipes(admin_client, recipes_repo, 5)
    one, five = await _recompute(ids[:1]), await _recompute(ids)
    assert one["unit"] == 1
    assert {t: five[t] for t in TABLES} == {t: one[t] for t in TABLES}


async def test_the_costs_are_those_of_recipes_costed_one_by_one(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    ids = await _recipes(admin_client, recipes_repo, 3)
    await _recompute(ids)
    together = [(await cost(admin_client, str(i)))["totals"] for i in ids]
    async with get_sessionmaker()() as db:
        for i in ids:
            await recipe_costing.recompute_recipe_core(db, i)
        await db.commit()
    assert [(await cost(admin_client, str(i)))["totals"] for i in ids] == together
    assert together[0]["consumed_cost"] == "0.4020"


async def test_a_failed_head_start_still_costs_every_recipe(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    ids = await _recipes(admin_client, recipes_repo, 2)

    async def broken(*_args):
        raise RuntimeError("no head start")

    monkeypatch.setattr(recipe_costing, "load_shared_by", broken)
    await _recompute(ids)


async def test_a_recipe_that_fails_after_writing_keeps_its_old_cost_and_harms_no_other(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    ids = sorted(await _recipes(admin_client, recipes_repo, 3), key=str)
    clean = await _recompute(ids)
    before = [(await cost(admin_client, str(i)))["totals"]["consumed_cost"] for i in ids]
    async with get_sessionmaker()() as db:
        barley = (
            await db.execute(select(PriceObservation).where(PriceObservation.price == 4))
        ).scalar_one()
    real = recipe_costing.recompute_recipe_core

    async def fails_first(db, recipe_id, **kwargs):
        done = await real(db, recipe_id, **kwargs)  # the shared rows are read, the cost written
        if recipe_id == ids[0]:
            raise RuntimeError("failed after writing")
        return done

    monkeypatch.setattr(recipe_costing, "recompute_recipe_core", fails_first)
    # The new price recomputes all three: barley doubles, so 100 g adds $0.40.
    await shelf(admin_client, str(barley.product_id), str(barley.vendor_location_id), "8.00")
    after = [(await cost(admin_client, str(i)))["totals"]["consumed_cost"] for i in ids]
    assert after[0] == before[0]
    assert [Decimal(a) - Decimal(b) for a, b in zip(after[1:], before[1:], strict=True)] == [
        Decimal("0.4")
    ] * 2

    async with get_sessionmaker()() as db:
        with reads() as seen:
            done = await recipe_cost_triggers.after_recipes_changed(db, ids, commit=True)
    assert (done.recipes_ok, done.recipes_failed) == (2, 1)
    assert seen["unit"] == clean["unit"] + 1  # read again after the rollback, and only once


async def test_nothing_is_kept_once_the_run_ends():
    async with get_sessionmaker()() as db:
        with run_cache.run_cache(db) as kept:
            first = await load_units(db)
            with run_cache.run_cache(db) as inner:  # a run inside a run shares it
                assert inner is kept
            assert await load_units(db) is first
        assert run_cache.kept_by(db) is None
        assert await load_units(db) is not first
