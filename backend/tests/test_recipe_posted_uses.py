"""Which posted prices the recipes rest on (issue 612). Stores and recipes are invented."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx

from tests.pricebook_helpers import make_product, shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_posted_prices import post_listing_price
from tests.test_recipe_costing import cost, market, recipe_by_path

BOWL = "---\ntitle: Harbor bowl\n---\nServe @barley{200%g}.\n"
SOUP = "---\ntitle: Anchor soup\n---\nSimmer @barley{100%g} with @leek{50%g}, then @barley{50%g}.\n"
LEEKS = "---\ntitle: Cove leeks\n---\nBraise @leek{300%g}.\n"
PIE = "---\ntitle: Dune pie\n---\nBake @barley{80%g}.\n"


async def uses(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get("/api/v1/recipes/posted-prices")
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def test_products_are_listed_by_the_recipes_that_rest_on_their_posted_price(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    assert await uses(admin_client) == []
    loc = await market(admin_client)
    barley = await make_product(admin_client, "Barley", "Barley bag", pack_qty="1", pack_unit="kg")
    leek = await make_product(admin_client, "Leek", "Leek bunch", pack_qty="500", pack_unit="g")
    # A posted price nothing uses is not worth recording.
    unused = await make_product(admin_client, "Fennel", "Fennel bulb", pack_qty="1", pack_unit="kg")
    old = datetime.now(UTC) - timedelta(days=200)
    await post_listing_price(loc, barley, "4.00")
    await post_listing_price(loc, leek, "3.00", when=old)
    await post_listing_price(loc, unused, "2.00")
    for name, body in (("bowl", BOWL), ("soup", SOUP), ("leeks", LEEKS), ("pie", PIE)):
        recipes_repo.write(f"{name}.cook", body)
    await admin_client.post("/api/v1/recipes/rescan")
    # Another basis has a snapshot of its own, which must not count the line twice.
    bowl = await recipe_by_path(admin_client, "bowl.cook")
    await cost(admin_client, bowl["id"], basis="cheapest")

    first, second = await uses(admin_client)
    assert first["product"] == {
        "id": barley["id"],
        "name": "Barley bag",
        "brand": None,
        "pack_qty": "1",
        "pack_unit": "kg",
        "pack_count": None,
        "piece_name": None,
    }
    assert first["ingredient_name"] == "Barley"
    assert (first["price"], first["qty"], first["unit"]) == ("4.0000", "1", "each")
    assert first["store_name"] == loc["vendor"]["name"] and first["stale"] is False
    # Two lines of one recipe are one recipe; recipes read by title.
    assert first["lines"] == 4
    assert [r["title"] for r in first["recipes"]] == ["Anchor soup", "Dune pie", "Harbor bowl"]
    assert second["product"]["id"] == leek["id"] and second["stale"] is True
    assert (second["lines"], len(second["recipes"])) == (2, 2)

    # A file that is gone costs nothing any more.
    recipes_repo.remove("pie.cook")
    await admin_client.post("/api/v1/recipes/rescan")
    assert len((await uses(admin_client))[0]["recipes"]) == 2

    # Recording a real price is all it takes to leave the list.
    await shelf(admin_client, barley["id"], loc["id"], "4.50")
    assert [u["product"]["id"] for u in await uses(admin_client)] == [leek["id"]]


async def test_it_needs_a_session(client: httpx.AsyncClient):
    assert (await client.get("/api/v1/recipes/posted-prices")).status_code == 401
