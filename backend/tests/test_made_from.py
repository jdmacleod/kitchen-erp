"""Juice costed from the fruit it is made from (07, 3D; #524, ruling J1).

Everything is invented. A moonlime is $0.50 and gives 30 ml, so 45 ml of moonlime
juice is 1.5 of them: $0.7500 used, and two bought.
"""

from __future__ import annotations

import uuid
from decimal import Decimal as D

import httpx
import pytest

from tests.catalog_helpers import make_ingredient
from tests.conftest import run_alembic
from tests.pricebook_helpers import make_product, shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_posted_prices import post_listing_price
from tests.test_recipe_costing import cost, indexed, market

SOUR = "Shake @moonlime juice{45%ml}.\n"


async def _fruit(client: httpx.AsyncClient, name: str = "Moonlime") -> dict:
    return await make_product(
        client, name, f"{name} loose", canonical_unit="each", pack_qty="1", pack_unit="each"
    )


@pytest.fixture
async def bar(admin_client: httpx.AsyncClient, recipes_repo: TempRepo) -> dict:  # noqa: F811
    loc = await market(admin_client)
    lime = await _fruit(admin_client)
    juice = await make_ingredient(admin_client, "Moonlime juice", canonical_unit="ml")
    recipe = await indexed(admin_client, recipes_repo, "sour.cook", SOUR)
    return {"loc": loc, "lime": lime, "juice": juice, "recipe": recipe}


async def put(client: httpx.AsyncClient, bar: dict, **over) -> httpx.Response:
    body = {"ingredient_id": bar["lime"]["ingredient"]["id"], "qty": "30", "unit": "ml", **over}
    return await client.put(f"/api/v1/ingredients/{bar['juice']['id']}/made-from", json=body)


async def the_line(client: httpx.AsyncClient, bar: dict) -> dict:
    [line] = (await cost(client, bar["recipe"]["id"]))["lines"]
    return line


async def test_a_juice_line_costs_from_the_fruit_and_is_unconfirmed_until_the_yield_is(
    admin_client: httpx.AsyncClient, bar: dict
):
    assert (await the_line(admin_client, bar))["status"] == "unpriced"
    r = await put(admin_client, bar)
    assert r.status_code == 200, r.text
    assert r.json()["made_from"] == {
        "ingredient_id": bar["lime"]["ingredient"]["id"],
        "ingredient_name": "Moonlime",
        "qty": "30",
        "unit": "ml",
        "confirmed": False,
    }
    assert r.json()["recomputed"] == 1
    # The fruit's first price reaches the juice's recipes (the trigger).
    await shelf(admin_client, bar["lime"]["id"], bar["loc"]["id"], "0.50")
    body = await cost(admin_client, bar["recipe"]["id"])
    [line] = body["lines"]
    assert (line["status"], line["consumed_cost"]) == ("priced", "0.7500")
    assert (D(line["packs"]), line["basket_cost"]) == (2, "1.0000")
    assert D(line["quantity"]["canonical_qty"]) == D("1.5")
    assert line["quantity"]["canonical_unit"] == "each"
    assert (line["bridge_kind"], line["bridge_confirmed"]) == ("made_from", False)
    assert line["made_from"]["ingredient_name"] == "Moonlime" and line["alternative"] is None
    assert line["line"]["ingredient_name"] == "Moonlime juice"
    assert D(body["unconfirmed_share"]) == 1

    assert (await put(admin_client, bar, confirmed=True)).status_code == 200
    body = await cost(admin_client, bar["recipe"]["id"])
    assert body["lines"][0]["bridge_confirmed"] is True and D(body["unconfirmed_share"]) == 0

    r = await admin_client.delete(f"/api/v1/ingredients/{bar['juice']['id']}/made-from")
    assert r.status_code == 200 and r.json()["made_from"] is None
    assert (await the_line(admin_client, bar))["status"] == "unpriced"


async def test_a_price_of_the_juice_wins_even_a_posted_one(
    admin_client: httpx.AsyncClient, bar: dict
):
    await shelf(admin_client, bar["lime"]["id"], bar["loc"]["id"], "0.50")
    assert (await put(admin_client, bar)).status_code == 200
    r = await admin_client.post(
        "/api/v1/products",
        json={
            "ingredient_id": bar["juice"]["id"],
            "name": "Moonlime juice bottle",
            "pack_qty": "1",
            "pack_unit": "l",
        },
    )
    assert r.status_code == 201, r.text
    bottle = r.json()
    await post_listing_price(bar["loc"], bottle, "10.00")
    assert (await put(admin_client, bar)).status_code == 200  # recomputes
    line = await the_line(admin_client, bar)
    assert (line["status"], line["consumed_cost"], line["made_from"]) == ("posted", "0.4500", None)
    await shelf(admin_client, bottle["id"], bar["loc"]["id"], "20.00")
    line = await the_line(admin_client, bar)
    assert (line["status"], line["consumed_cost"], line["made_from"]) == ("priced", "0.9000", None)


async def test_a_yield_in_another_unit_and_a_fruit_priced_by_weight(
    admin_client: httpx.AsyncClient, bar: dict
):
    # 100 g to a sunlemon at $4.00 a kg is $0.40 each; 45 ml at 3 tbsp each is about one.
    lemon = await make_product(
        admin_client, "Sunlemon", "Sunlemon bag", pack_qty="1", pack_unit="kg"
    )
    lemon_id = lemon["ingredient"]["id"]
    await shelf(admin_client, lemon["id"], bar["loc"]["id"], "4.00")
    assert (
        await put(admin_client, bar, ingredient_id=lemon_id, qty="3", unit="tbsp", confirmed=True)
    ).status_code == 200
    # Nothing says what one weighs, so the line stays as it was.
    assert (await the_line(admin_client, bar))["status"] == "unpriced"
    r = await admin_client.post(
        f"/api/v1/ingredients/{lemon_id}/measures",
        json={"label": "each", "canonical_qty": "100", "source": "manual"},
    )
    assert r.status_code == 201, r.text
    line = await the_line(admin_client, bar)
    assert line["status"] == "priced" and line["quantity"]["canonical_unit"] == "g"
    assert D("0.40") < D(line["consumed_cost"]) < D("0.41")
    # The weight of one is itself unconfirmed, so the line is.
    assert line["bridge_confirmed"] is False


async def test_loose_fruit_is_bought_whole(admin_client: httpx.AsyncClient, bar: dict):
    # No pack size: 1.5 are used, two are bought.
    loose = await make_product(admin_client, "Dusklime", "Dusklime loose", canonical_unit="each")
    await shelf(admin_client, loose["id"], bar["loc"]["id"], "0.50")
    r = await put(admin_client, bar, ingredient_id=loose["ingredient"]["id"])
    assert r.status_code == 200, r.text
    line = await the_line(admin_client, bar)
    assert (line["consumed_cost"], line["basket_cost"], line["packs"]) == ("0.7500", "1.0000", None)


async def test_a_merge_drops_a_yield_the_survivor_cannot_convert_and_says_so(
    admin_client: httpx.AsyncClient, bar: dict
):
    assert (await put(admin_client, bar)).status_code == 200
    for unit, dropped in (("g", "Moonlime"), ("ml", None)):
        keep = await make_ingredient(admin_client, f"Kept juice {unit}", canonical_unit=unit)
        r = await admin_client.post(
            "/api/v1/ingredients/merge/preview",
            json={
                "survivor_id": keep["id"],
                "loser_id": bar["juice"]["id"],
                "name": f"Kept juice {unit}",
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["made_from_dropped"] == dropped
    # The merge itself, into the one that can hold the yield.
    r = await admin_client.post(
        "/api/v1/ingredients/merge",
        json={
            "survivor_id": keep["id"],
            "loser_id": bar["juice"]["id"],
            "name": keep["name"],
            "copy_measures": [],
        },
    )
    assert r.status_code == 200 and r.json()["made_from_dropped"] is None, r.text
    r = await admin_client.get(f"/api/v1/ingredients/{keep['id']}")
    made = r.json()["made_from"]
    assert (made["ingredient_name"], D(made["qty"]), made["unit"]) == ("Moonlime", 30, "ml")


async def test_what_is_refused(admin_client: httpx.AsyncClient, bar: dict):
    for over, status, code in (
        ({"ingredient_id": bar["juice"]["id"]}, 422, "made_from_itself"),
        ({"ingredient_id": str(uuid.uuid4())}, 404, "not_found"),
        ({"unit": "g"}, 422, "made_from_unit"),
        ({"unit": "smidgeonish"}, 422, "unknown_unit"),
    ):
        r = await put(admin_client, bar, **over)
        assert r.status_code == status and r.json()["error"]["code"] == code, r.text
    assert (await put(admin_client, bar, qty="0")).status_code == 422
    r = await admin_client.get(f"/api/v1/ingredients/{bar['juice']['id']}")
    assert r.json()["made_from"] is None


async def test_merging_the_fruit_carries_what_is_made_from_it(
    admin_client: httpx.AsyncClient, bar: dict
):
    assert (await put(admin_client, bar)).status_code == 200
    green = await _fruit(admin_client, "Green moonlime")
    await shelf(admin_client, green["id"], bar["loc"]["id"], "1.00")
    from app.core.db import get_sessionmaker
    from app.models import Ingredient
    from app.services import made_from

    async with get_sessionmaker()() as db:
        loser = await db.get(Ingredient, uuid.UUID(bar["lime"]["ingredient"]["id"]))
        survivor = await db.get(Ingredient, uuid.UUID(green["ingredient"]["id"]))
        juice = await db.get(Ingredient, uuid.UUID(bar["juice"]["id"]))
        await made_from.carry(db, survivor, loser)
        await db.commit()
        await db.refresh(juice)
        assert juice.made_from_ingredient_id == survivor.id
        # The juice merged into its own fruit is made from nothing.
        await made_from.carry(db, survivor, juice)
        assert survivor.made_from_ingredient_id is None


async def test_migration_0072_goes_down_and_up(owner_conn):
    from app.core.db import dispose_engine

    async def columns() -> set[str]:
        rows = await owner_conn.fetch(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_name = 'ingredient' AND column_name LIKE 'made_from%'"
        )
        return {r["column_name"] for r in rows}

    run_alembic("downgrade", "0071")
    await dispose_engine()
    try:
        assert await columns() == set()
    finally:
        run_alembic("upgrade", "head")
        await dispose_engine()
    assert len(await columns()) == 4
