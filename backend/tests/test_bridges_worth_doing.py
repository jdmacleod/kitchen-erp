"""Bridges worth doing: in a recipe, or bought on two days in the last year (04; #592).
Home counts them and the page lists them first. Vendors and products are invented."""

from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import get_settings
from tests.pricebook_helpers import make_location, make_product, shelf

BRIDGES = "/api/v1/price-book/needs-bridge"


def zone() -> ZoneInfo:
    return ZoneInfo(get_settings().household_timezone)


def year_ago() -> datetime:
    """Midnight a year ago today, in the household's timezone."""
    today = datetime.now(zone()).date()
    try:
        day = today.replace(year=today.year - 1)
    except ValueError:  # 29 February
        day = today.replace(year=today.year - 1, day=28)
    return datetime.combine(day, time(), zone())


@pytest.fixture
async def shop(admin_client) -> dict:
    return await make_location(admin_client, "Pellar Grocer", "Pellar Grocer")


async def waiting(client, shop: dict, name: str) -> dict:
    """A product with one price that needs a pack size."""
    product = await make_product(client, name, f"Harbor {name}")
    await shelf(client, product["id"], shop["id"], "4.10")
    return product


async def bought(conn, admin, shop: dict, product: dict, at: datetime, status="committed") -> None:
    purchase = uuid.uuid4()
    await conn.execute(
        "INSERT INTO purchase (id, vendor_location_id, purchased_at, total, status, source, "
        "entered_by, flags) VALUES ($1, $2, $3, 4, $4, 'manual', $5, '{}')",
        purchase,
        uuid.UUID(shop["id"]),
        at,
        status,
        admin.id,
    )
    await conn.execute(
        "INSERT INTO purchase_line (id, purchase_id, seq, line_kind, product_id, line_total, "
        "resolution, flags, suggestions) VALUES ($1, $2, 1, 'item', $3, 4, 'manual', '{}', '[]')",
        uuid.uuid4(),
        purchase,
        uuid.UUID(product["id"]),
    )


async def in_recipe(conn, product: dict, title: str, status: str = "ok") -> None:
    recipe = uuid.uuid4()
    await conn.execute(
        "INSERT INTO recipe (id, path, title, content_hash, dirty, status, last_indexed_at, "
        "last_seen_at, created_at, updated_at) "
        "VALUES ($1, $2, $3, 'abc', false, $4, now(), now(), now(), now())",
        recipe,
        f"{title}.cook",
        title,
        status,
    )
    # Named twice in one recipe is still one recipe.
    for seq in (1, 2):
        await conn.execute(
            "INSERT INTO recipe_ingredient (id, recipe_id, seq, raw_name, name_norm, qty_kind, "
            "resolution, negligible, yield_mode, ingredient_id) "
            "VALUES ($1, $2, $3, 'x', 'x', 'none', 'manual', false, 'auto', $4)",
            uuid.uuid4(),
            recipe,
            seq,
            uuid.UUID(product["ingredient"]["id"]),
        )


async def listed(client) -> list[tuple[str, int, int, bool]]:
    items = (await client.get(BRIDGES)).json()["items"]
    return [
        (i["ingredient"]["name"], i["recipe_count"], i["bought_days"], i["worth_doing"])
        for i in items
    ]


async def home(client) -> list[str]:
    items = (await client.get("/api/v1/inbox")).json()["items"]
    return [i["title"] for i in items if i["kind"] == "bridge"]


async def test_worth_doing_comes_first_most_used_first_and_home_counts_only_those(
    admin_client, admin, shop, owner_conn
):
    rye, oat, bran, _spelt = [
        await waiting(admin_client, shop, n) for n in ("Rye", "Oat", "Bran", "Spelt")
    ]
    assert await home(admin_client) == []  # four waiting, none worth a row
    now = datetime.now(zone())
    await in_recipe(owner_conn, rye, "loaf")
    await in_recipe(owner_conn, bran, "gone", status="missing")  # its file was deleted
    for days in (1, 8, 15):
        await bought(owner_conn, admin, shop, oat, now - timedelta(days=days))
    await bought(owner_conn, admin, shop, bran, now - timedelta(days=1))
    assert await listed(admin_client) == [
        ("Oat", 0, 3, True),
        ("Rye", 1, 0, True),
        # The rest, newest price first.
        ("Spelt", 0, 0, False),
        ("Bran", 0, 1, False),
    ]
    assert await home(admin_client) == ["2 products need a pack size before their prices compare"]


async def test_two_days_within_a_year_count_in_the_households_timezone(
    admin_client, admin, shop, owner_conn
):
    rye, oat, bran = [await waiting(admin_client, shop, n) for n in ("Rye", "Oat", "Bran")]
    first = year_ago()
    recent = datetime.combine(datetime.now(zone()).date() - timedelta(days=3), time(), zone())
    # A year ago today still counts; a minute earlier is the day before.
    await bought(owner_conn, admin, shop, rye, first)
    await bought(owner_conn, admin, shop, rye, recent)
    await bought(owner_conn, admin, shop, oat, first - timedelta(minutes=1))
    await bought(owner_conn, admin, shop, oat, recent)
    # Twice in one household day is one day, though UTC may call it two.
    await bought(owner_conn, admin, shop, bran, recent + timedelta(minutes=1))
    await bought(owner_conn, admin, shop, bran, recent + timedelta(hours=23))
    # A draft is not a purchase yet.
    await bought(owner_conn, admin, shop, bran, first + timedelta(days=9), status="draft")
    assert {name: (days, worth) for name, _, days, worth in await listed(admin_client)} == {
        "Rye": (2, True),
        "Oat": (1, False),
        "Bran": (1, False),
    }
