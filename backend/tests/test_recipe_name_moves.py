"""Moving a recipe name to another ingredient (07, 3C; #524, ruling J2).

Recipes, products and prices are invented: a 1 kg bag at $4.00 is $0.004000 per g.
"""

from __future__ import annotations

import uuid

import httpx
import pytest

from tests.catalog_helpers import make_ingredient
from tests.catalog_helpers import make_product as make_sibling_product
from tests.pricebook_helpers import make_product, shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_recipe_costing import cost, indexed, lines_by_name, market
from tests.test_recipe_resolution import alias_rows, spell

MOVE = "/api/v1/recipes/resolve/move"
BOWL = "Stir @moon dust{100%g} into @barley{200%g}.\n"
CAKE = "Fold in @moon dusts{50%g}, then @moon dust{25%g}.\n"


@pytest.fixture
async def moon(admin_client: httpx.AsyncClient, recipes_repo: TempRepo) -> dict:  # noqa: F811
    """ "moon dust" spells Moon rock in two recipes; Moon flour is where it belongs."""
    rock = await make_ingredient(admin_client, "Moon rock")
    await spell(rock["id"], "moon dust")
    loc = await market(admin_client)
    flour = await make_product(
        admin_client, "Moon flour", "Moon flour bag", pack_qty="1", pack_unit="kg"
    )
    await shelf(admin_client, flour["id"], loc["id"], "4.00")
    bowl = await indexed(admin_client, recipes_repo, "bowl.cook", BOWL)
    cake = await indexed(admin_client, recipes_repo, "cake.cook", CAKE)
    return {"rock": rock, "flour": flour["ingredient"], "bag": flour, "bowl": bowl, "cake": cake}


async def preview(client: httpx.AsyncClient, name: str, ingredient_id: str) -> httpx.Response:
    return await client.get(MOVE, params={"name_norm": name, "ingredient_id": ingredient_id})


async def move(client: httpx.AsyncClient, moon: dict, **target) -> httpx.Response:
    body = {"name_norm": "moon dust", "from_ingredient_id": moon["rock"]["id"], **target}
    return await client.post(MOVE, json=body)


async def test_the_preview_says_what_moves_and_moves_nothing(
    admin_client: httpx.AsyncClient, moon: dict
):
    r = await preview(admin_client, "moon dust", moon["rock"]["id"])
    assert r.status_code == 200, r.text
    use = r.json()
    assert use["ingredient"]["name"] == "Moon rock" and use["own_name"] is False
    assert use["other_names"] == ["moon dusts"]
    assert (use["lines"], use["pins"]) == (3, 0)
    assert [x["path"] for x in use["recipes"]] == ["bowl.cook", "cake.cook"]
    assert (await alias_rows())["moon dust"].ingredient_id == uuid.UUID(moon["rock"]["id"])


async def test_every_line_with_the_name_follows_and_is_costed_again(
    admin_client: httpx.AsyncClient,
    moon: dict,
    recipes_repo: TempRepo,  # noqa: F811
):
    before = lines_by_name(await cost(admin_client, moon["bowl"]["id"]))["moon dust"]
    assert before["status"] == "unpriced"
    r = await move(admin_client, moon, ingredient_id=moon["flour"]["id"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["lines"], out["recipes"], out["unpinned"]) == (3, 2, 0)
    assert out["ingredient"]["name"] == "Moon flour"
    line = lines_by_name(await cost(admin_client, moon["bowl"]["id"]))["moon dust"]
    assert (line["line"]["ingredient_name"], line["consumed_cost"]) == ("Moon flour", "0.4000")
    cake = lines_by_name(await cost(admin_client, moon["cake"]["id"]))
    assert {x["line"]["ingredient_name"] for x in cake.values()} == {"Moon flour"}
    # The spelling moved, so a recipe written later resolves the same way.
    assert (await alias_rows())["moon dust"].ingredient_id == uuid.UUID(moon["flour"]["id"])
    later = await indexed(admin_client, recipes_repo, "later.cook", "Eat @moon dust{10%g}.\n")
    [line] = (await cost(admin_client, later["id"]))["lines"]
    assert line["line"]["ingredient_name"] == "Moon flour"
    # The name was seen on Moon rock, which it no longer means.
    r = await move(admin_client, moon, ingredient_id=moon["flour"]["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "name_moved"


async def test_a_second_move_takes_the_plurals_along_again(
    admin_client: httpx.AsyncClient, moon: dict
):
    assert (await move(admin_client, moon, ingredient_id=moon["flour"]["id"])).status_code == 200
    sand = await make_ingredient(admin_client, "Moon sand")
    use = (await preview(admin_client, "moon dust", moon["flour"]["id"])).json()
    assert (use["lines"], use["other_names"]) == (3, ["moon dusts"])
    r = await admin_client.post(
        MOVE,
        json={
            "name_norm": "moon dust",
            "from_ingredient_id": moon["flour"]["id"],
            "ingredient_id": sand["id"],
        },
    )
    assert r.status_code == 200 and r.json()["lines"] == 3, r.text
    cake = lines_by_name(await cost(admin_client, moon["cake"]["id"]))
    assert {x["line"]["ingredient_name"] for x in cake.values()} == {"Moon sand"}


async def test_a_name_moves_to_an_ingredient_created_with_that_name(
    admin_client: httpx.AsyncClient, moon: dict
):
    r = await move(
        admin_client,
        moon,
        ingredient={"name": "Moon dust", "category": "pantry", "keep_name": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["ingredient"]["name"] == "Moon dust"
    assert "moon dust" not in await alias_rows()  # its own name now, not a spelling
    line = lines_by_name(await cost(admin_client, moon["bowl"]["id"]))["moon dust"]
    assert line["line"]["ingredient_name"] == "Moon dust"


async def test_a_name_moves_with_its_plurals_to_the_ingredient_called_that(
    admin_client: httpx.AsyncClient, moon: dict
):
    dust = await make_ingredient(admin_client, "Moon dust")
    assert (await alias_rows())["moon dusts"].ingredient_id == uuid.UUID(dust["id"])
    r = await move(admin_client, moon, ingredient_id=dust["id"])
    assert r.status_code == 200 and r.json()["lines"] == 3, r.text
    cake = lines_by_name(await cost(admin_client, moon["cake"]["id"]))
    assert {x["line"]["ingredient_name"] for x in cake.values()} == {"Moon dust"}


async def test_a_pin_of_the_old_ingredient_goes(admin_client: httpx.AsyncClient, moon: dict):
    slab = await make_sibling_product(admin_client, moon["rock"]["id"], "Moon rock slab")
    r = await admin_client.put(
        f"/api/v1/recipes/{moon['bowl']['id']}/pins/moon dust", json={"product_id": slab["id"]}
    )
    assert r.status_code == 200, r.text
    assert (await preview(admin_client, "moon dust", moon["rock"]["id"])).json()["pins"] == 1
    r = await move(admin_client, moon, ingredient_id=moon["flour"]["id"])
    assert r.status_code == 200 and r.json()["unpinned"] == 1
    line = lines_by_name(await cost(admin_client, moon["bowl"]["id"]))["moon dust"]
    assert line["pinned"] is False and line["status"] == "priced"


async def test_what_a_move_refuses(admin_client: httpx.AsyncClient, moon: dict):
    async def refused(r: httpx.Response, status: int, code: str) -> None:
        assert r.status_code == status and r.json()["error"]["code"] == code, r.text

    # An ingredient's own name would still name it.
    barley = await make_ingredient(admin_client, "Barley")
    r = await admin_client.post("/api/v1/recipes/rescan")
    assert r.status_code == 200, r.text
    use = (await preview(admin_client, "barley", barley["id"])).json()
    assert use["own_name"] is True and use["lines"] == 1
    body = {"name_norm": "barley", "from_ingredient_id": barley["id"]}
    r = await admin_client.post(MOVE, json={**body, "ingredient_id": moon["flour"]["id"]})
    await refused(r, 409, "own_name")

    await refused(
        await move(admin_client, moon, ingredient_id=moon["rock"]["id"]), 409, "same_ingredient"
    )
    await refused(await preview(admin_client, "no such name", barley["id"]), 404, "not_found")
    assert (await move(admin_client, moon)).status_code == 422
    # Once another ingredient is called that, the name goes there or nowhere.
    await make_ingredient(admin_client, "Moon dust")
    r = await move(admin_client, moon, ingredient_id=moon["flour"]["id"])
    await refused(r, 409, "alias_taken")
    assert r.json()["error"]["details"]["holder"] == "Moon dust"
    # A refused move left the spelling where it was.
    assert (await alias_rows())["moon dust"].ingredient_id == uuid.UUID(moon["rock"]["id"])
    assert (await preview(admin_client, "moon dust", moon["rock"]["id"])).json()["lines"] == 3


async def test_moving_a_name_needs_a_session(client: httpx.AsyncClient):
    some = str(uuid.uuid4())
    assert (await preview(client, "moon dust", some)).status_code == 401
    r = await client.post(
        MOVE, json={"name_norm": "x", "from_ingredient_id": some, "ingredient_id": some}
    )
    assert r.status_code == 401
