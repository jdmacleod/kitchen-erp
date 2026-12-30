"""A kind of an ingredient fills its parent's list item and Compare cell where a store
has no price for the parent's own (17, 4B; 04, Compare; #525). Vendors, products and
prices are invented; the geography is synthetic."""

from __future__ import annotations

import uuid
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models import ShoppingListItem
from app.services import trip_offers
from tests.catalog_helpers import make_ingredient, make_product
from tests.pricebook_helpers import shelf
from tests.test_trip_planner import (  # noqa: F401
    TRIPS,
    add_item,
    kitchen,
    no_network,
    plan_trip,
    shops,
    variant,
)


@pytest.fixture
async def bar(admin_client: httpx.AsyncClient, shops: dict) -> dict:  # noqa: F811
    """Whiskey at the chain for 40.00 a litre; bourbon there for 20.00 and at the stall
    for 25.00."""
    out = {}
    for name in ("whiskey", "bourbon"):
        out[name] = await make_ingredient(admin_client, name, canonical_unit="ml")
        out[f"{name} bottle"] = await make_product(
            admin_client, out[name]["id"], f"Harbor {name}", pack_qty="1", pack_unit="l"
        )
    for name, shop, price in (
        ("whiskey", "north", "40.00"),
        ("bourbon", "north", "20.00"),
        ("bourbon", "stall", "25.00"),
    ):
        await shelf(admin_client, out[f"{name} bottle"]["id"], shops[shop]["id"], price)
    return out


async def link(client: httpx.AsyncClient, kind: dict, parent: dict) -> None:
    r = await client.put(
        f"/api/v1/ingredients/{kind['id']}/parent", json={"parent_id": parent["id"]}
    )
    assert r.status_code == 200, r.text


async def test_each_store_fills_the_item_with_its_own_product_first_then_a_kind(
    admin_client,
    db_session,
    kitchen,  # noqa: F811
    shops,  # noqa: F811
    bar,
):
    amounts = [{"amount": "700", "unit": "ml"}]
    ids = {
        name: (
            await add_item(admin_client, kitchen, ingredient_id=bar[name]["id"], amounts=amounts)
        )["id"]
        for name in ("whiskey", "bourbon")
    }
    north, stall = (uuid.UUID(shops[s]["id"]) for s in ("north", "stall"))

    async def filled() -> dict[tuple[str, uuid.UUID], tuple[str, str]]:
        db_session.expire_all()
        items = list(
            (
                await db_session.execute(
                    select(ShoppingListItem).options(selectinload(ShoppingListItem.amounts))
                )
            ).scalars()
        )
        book = await trip_offers.offers(db_session, items, [north, stall], get_settings())
        await db_session.commit()
        name_of = {uuid.UUID(v): k for k, v in ids.items()}
        bottle_of = {bar[f"{n} bottle"]["id"]: n for n in ids}
        return {
            (name_of[item], loc): (bottle_of[str(o.product_id)], str(o.line_cost))
            for (item, loc), o in book.offers.items()
        }

    alone = {
        ("whiskey", north): ("whiskey", "40.0000"),
        ("bourbon", north): ("bourbon", "20.0000"),
        ("bourbon", stall): ("bourbon", "25.0000"),
    }
    assert await filled() == alone
    await link(admin_client, bar["bourbon"], bar["whiskey"])
    # The chain has a whiskey, so its cheaper bourbon isn't taken; the stall has none.
    assert await filled() == alone | {("whiskey", stall): ("bourbon", "25.0000")}


async def test_done_here_records_a_kind_bought_loose_in_the_lists_terms(
    admin_client,
    kitchen,  # noqa: F811
    shops,  # noqa: F811
    no_network,  # noqa: F811
):
    """100 ml is 140 g by the general ingredient's density; the kind has none."""
    syrup = await make_ingredient(
        admin_client,
        "Moonsyrup",
        canonical_unit="g",
        density_g_per_ml="1.4",
        density_source="manual",
    )
    dark = await make_ingredient(admin_client, "Dark moonsyrup", canonical_unit="g")
    loose = await make_product(admin_client, dark["id"], "Dark moonsyrup, loose")
    await shelf(admin_client, loose["id"], shops["north"]["id"], "0.02", qty="1", unit="g")
    await link(admin_client, dark, syrup)
    await add_item(
        admin_client,
        kitchen,
        ingredient_id=syrup["id"],
        amounts=[{"amount": "100", "unit": "ml"}],
    )
    plan = await plan_trip(admin_client, kitchen, max_stops=1)
    [stop] = variant(plan, "balanced")["stops"]
    assert (stop["items"][0]["product_id"], stop["items"][0]["line_cost"]) == (
        loose["id"],
        "2.8000",
    )
    url = f"{TRIPS}/{plan['id']}"
    chosen = variant(plan, "balanced")["id"]
    assert (
        await admin_client.post(f"{url}/choose", json={"variant_id": chosen})
    ).status_code == 200
    screen = (await admin_client.get(f"{url}/stops/1")).json()
    r = await admin_client.post(
        f"{url}/stops/1/done",
        json={"checked_item_ids": [screen["items"][0]["id"]]},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 200, r.text
    bought = (await admin_client.get(f"/api/v1/purchases/{r.json()['purchase_id']}")).json()
    [line] = bought["lines"]
    assert (line["product"]["id"], line["unit"]) == (loose["id"], "g")
    assert Decimal(line["qty"]) == 140


async def test_compare_shows_a_kind_only_where_the_vendor_has_none_of_its_own(admin_client, bar):
    async def cells(*names: str) -> dict[str, dict[str, tuple]]:
        r = await admin_client.post(
            "/api/v1/price-book/compare", json={"ingredient_ids": [bar[n]["id"] for n in names]}
        )
        body = r.json()
        vendors = {v["id"]: v["name"] for v in body["vendors"]}
        return {
            row["ingredient_name"]: {
                vendors[v]: (c["product_name"], c["kind_name"]) for v, c in row["cells"].items()
            }
            for row in body["rows"]
        }

    own = {"Harbor Chain": ("Harbor whiskey", None)}
    assert await cells("whiskey") == {"whiskey": own}
    await link(admin_client, bar["bourbon"], bar["whiskey"])
    assert await cells("whiskey", "bourbon") == {
        "whiskey": own | {"Pier stall": ("Harbor bourbon", "bourbon")},
        "bourbon": {
            "Harbor Chain": ("Harbor bourbon", None),
            "Pier stall": ("Harbor bourbon", None),
        },
    }


async def test_compare_prefers_an_own_price_in_another_unit_and_drops_a_kind_whose_unit_changed(
    admin_client,
    shops,  # noqa: F811
    owner_conn,
):
    lettuce = await make_ingredient(admin_client, "Moon lettuce", canonical_unit="g")
    romaine = await make_ingredient(admin_client, "Moon romaine", canonical_unit="g")
    bunch = await make_product(admin_client, lettuce["id"], "Moon lettuce, bunch")
    loose = await make_product(admin_client, romaine["id"], "Moon romaine, loose")
    await shelf(admin_client, bunch["id"], shops["north"]["id"], "2.00", qty="1", unit="bunch")
    for shop in ("north", "stall"):
        await shelf(admin_client, loose["id"], shops[shop]["id"], "0.01", qty="1", unit="g")
    await link(admin_client, romaine, lettuce)

    async def shown() -> set[str]:
        r = await admin_client.post(
            "/api/v1/price-book/compare", json={"ingredient_ids": [lettuce["id"]]}
        )
        return {c["product_name"] for row in r.json()["rows"] for c in row["cells"].values()}

    # The chain's own bunch has no price by weight, and still comes before its romaine.
    assert await shown() == {"Moon lettuce, bunch", "Moon romaine, loose"}
    await owner_conn.execute(
        "UPDATE ingredient SET canonical_unit = 'ml' WHERE id = $1", uuid.UUID(romaine["id"])
    )
    assert await shown() == {"Moon lettuce, bunch"}
