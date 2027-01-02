"""What the application answers about what is at home (21, 5A.1 to 5A.9). All invented."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg
import httpx
import pytest

from app.catalog.at_home import Bought, Said, answer
from app.core.db import get_sessionmaker
from app.services import at_home
from app.services.best_by import local_date
from tests.catalog_helpers import make_ingredient, make_product
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase
from tests.test_at_home import kitchen

TODAY = date(2027, 4, 10)
MARCH = [Bought(date(2027, 3, d)) for d in (1, 15, 29)]
URL = "/api/v1/at-home"


# --- the rules ----------------------------------------------------------------------


def test_out_holds_until_it_is_bought_again():
    said = Said(have=False, day=date(2027, 4, 2))
    found = answer(MARCH, TODAY, said=said)
    assert (found.state, found.out, found.reason) == ("unlikely", True, "Marked out 8 days ago")
    since = answer(MARCH, TODAY, said=Said(have=False, day=date(2027, 3, 20), bought_since=True))
    assert (since.state, since.out) == ("probably", False)


@pytest.mark.parametrize(
    ("age", "state"), [(0, "probably"), (30, "probably"), (31, "maybe"), (61, "unlikely")]
)
def test_have_on_something_never_bought_fades_by_its_keep_time(age: int, state: str):
    said = Said(have=True, day=TODAY - timedelta(days=age))
    assert answer([], TODAY, said=said, keeps=60).state == state


def test_have_with_no_keep_time_is_known_that_day_only():
    assert answer([], TODAY, said=Said(True, TODAY)).state == "probably"
    found = answer([], TODAY, said=Said(True, TODAY - timedelta(days=1)))
    assert (found.state, found.reason) == ("unknown", "Seen 1 day ago")


def test_have_starts_the_usual_gap_again():
    late = date(2027, 4, 30)
    assert answer(MARCH, late).state == "unlikely"
    found = answer(MARCH, late, said=Said(True, date(2027, 4, 25)))
    assert (found.state, found.reason) == (
        "probably",
        "Bought about every 14 days; seen 5 days ago",
    )


def test_a_staple_is_there_until_someone_says_it_is_out():
    assert answer([], TODAY, staple=True).reason == "Staple"
    assert answer([], TODAY, staple=True, said=Said(True, date(2026, 1, 1))).state == "probably"
    found = answer([], TODAY, staple=True, said=Said(False, TODAY))
    assert (found.out, found.reason) == (True, "Marked out today")


# --- over HTTP ----------------------------------------------------------------------


@pytest.fixture
async def home(admin_client: httpx.AsyncClient, admin, owner_conn: asyncpg.Connection):
    """Two kitchens, each with a shop, and ``buy`` to bring something home."""
    shops = {n: await make_location(admin_client, n, n) for n in ("Harbor Grocer", "Quay Foods")}
    here, there = await kitchen(owner_conn, "Main"), await kitchen(owner_conn, "Cabin")
    for shop, place in (("Harbor Grocer", here), ("Quay Foods", there)):
        await owner_conn.execute(
            "UPDATE vendor_location SET home_base_id = $1 WHERE id = $2",
            place,
            uuid.UUID(shops[shop]["id"]),
        )

    async def buy(product: dict[str, Any], days_ago: int, shop: str = "Harbor Grocer", **set_):
        at = datetime.now(UTC) - timedelta(days=days_ago)
        line = {"raw_text": "x", "line_total": "3.00"}
        pid = uuid.UUID(
            await make_receipt_purchase(admin.id, shops[shop]["id"], [line], purchased_at=at)
        )
        values = {
            "product_id": uuid.UUID(product["id"]),
            "best_by": local_date(at) + timedelta(days=60),
            "best_by_source": "inferred",
            "stored_in": "room",
        } | set_
        sets = ", ".join(f"{column} = ${n}" for n, column in enumerate(values, start=2))
        await owner_conn.execute(
            f"UPDATE purchase_line SET {sets} WHERE purchase_id = $1", pid, *values.values()
        )
        await owner_conn.execute("UPDATE purchase SET status = 'committed' WHERE id = $1", pid)

    return str(here), str(there), buy


async def read(client: httpx.AsyncClient, kitchen_id: str) -> dict[str, Any]:
    r = await client.get(URL, params={"home_base_id": kitchen_id})
    assert r.status_code == 200, r.text
    return {i["name"]: i for i in r.json()["items"]}


async def say(client: httpx.AsyncClient, kitchen_id: str, ingredient: dict, said: str) -> dict:
    r = await client.post(
        f"{URL}/marks",
        json={"home_base_id": kitchen_id, "ingredient_id": ingredient["id"], "said": said},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_mark_changes_one_kitchen_and_can_be_taken_back(admin_client, home):
    here, there, buy = home
    jam = await make_ingredient(admin_client, "plum jam")
    product = await make_product(admin_client, jam["id"], "plum jam")
    await buy(product, 9)
    await buy(product, 9, shop="Quay Foods")
    before = await read(admin_client, here)
    assert before["plum jam"]["state"] == "probably"
    made = await say(admin_client, here, jam, "out")
    assert made["item"]["out"] and made["item"]["reason"] == "Marked out today"
    assert (await read(admin_client, here))["plum jam"]["out"]
    assert (await read(admin_client, there))["plum jam"]["state"] == "probably"
    assert (await admin_client.delete(f"{URL}/marks/{made['id']}")).status_code == 204
    assert await read(admin_client, here) == before
    assert (await admin_client.delete(f"{URL}/marks/{made['id']}")).status_code == 404


async def test_an_older_receipt_reviewed_late_leaves_it_out(admin_client, home, owner_conn):
    here, _, buy = home
    jam = await make_ingredient(admin_client, "plum jam")
    product = await make_product(admin_client, jam["id"], "plum jam")
    await say(admin_client, here, jam, "out")
    await owner_conn.execute("UPDATE at_home_mark SET said_at = now() - interval '3 days'")
    await buy(product, 5)
    assert (await read(admin_client, here))["plum jam"]["out"]
    await buy(product, 1)
    found = (await read(admin_client, here))["plum jam"]
    assert (found["state"], found["out"]) == ("probably", False)


async def test_a_staple_is_what_a_person_says_for_every_kitchen(admin_client, home):
    here, there, _ = home
    salt = await make_ingredient(admin_client, "smoked salt")
    assert "smoked salt" not in await read(admin_client, here)
    r = await admin_client.put(f"{URL}/staples/{salt['id']}", json={"staple": True})
    assert r.json() == {"ingredient_id": salt["id"], "staple": True, "source": "said"}
    for kitchen_id in (here, there):
        assert (await read(admin_client, kitchen_id))["smoked salt"]["reason"] == "Staple"
    r = await admin_client.put(f"{URL}/staples/{salt['id']}", json={"staple": None})
    assert r.json()["source"] == "assumed" and not r.json()["staple"]
    assert "smoked salt" not in await read(admin_client, here)


async def test_a_merged_ingredient_keeps_the_history_of_both(admin_client, home, owner_conn):
    here, _, buy = home
    old = await make_ingredient(admin_client, "plum jelly")
    jam = await make_ingredient(admin_client, "plum jam")
    await buy(await make_product(admin_client, old["id"], "plum jelly"), 40)
    await say(admin_client, here, old, "out")
    await owner_conn.execute(
        "UPDATE ingredient SET merged_into = $1, active = false WHERE id = $2",
        uuid.UUID(jam["id"]),
        uuid.UUID(old["id"]),
    )
    found = await read(admin_client, here)
    assert set(found) == {"plum jam"} and found["plum jam"]["out"]


async def test_the_same_day_gives_the_same_answer(admin_client, home):
    here, _, buy = home
    jam = await make_ingredient(admin_client, "plum jam")
    await buy(await make_product(admin_client, jam["id"], "plum jam"), 20)
    now = datetime.now(UTC) + timedelta(days=15)
    async with get_sessionmaker()() as db:
        first = await at_home.read_kitchen(db, uuid.UUID(here), now)
        again = await at_home.read_kitchen(db, uuid.UUID(here), now)
    key = uuid.UUID(jam["id"])
    assert first.known[key].answer == again.known[key].answer
    assert first.known[key].answer.state == "maybe"


async def test_what_it_needs_and_what_it_refuses(admin_client, home):
    here, _, _ = home
    r = await admin_client.get(URL)
    assert r.status_code == 422  # the kitchen is never inferred
    r = await admin_client.get(URL, params={"home_base_id": str(uuid.uuid4())})
    assert r.status_code == 404
    r = await admin_client.get(URL, params={"home_base_id": here})
    assert r.json()["has_purchases"] is False and r.json()["items"] == []
    r = await admin_client.post(
        f"{URL}/marks",
        json={"home_base_id": here, "ingredient_id": str(uuid.uuid4()), "said": "out"},
    )
    assert r.status_code == 404


async def test_the_migration_goes_back(owner_conn: asyncpg.Connection):
    from tests.conftest import run_alembic

    try:
        assert run_alembic("downgrade", "0081").returncode == 0
        assert await owner_conn.fetchval("SELECT to_regclass('at_home_mark')") is None
    finally:
        assert run_alembic("upgrade", "head").returncode == 0
