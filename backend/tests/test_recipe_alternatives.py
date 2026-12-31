"""Costing a line from an alternative in its note, and the list's words for it (#434).

Stores, products and recipes are invented. A 1 kg bag at $4.00 is $0.004000 per g,
so 200 g comes to $0.8000; at $6.00, $1.2000.
"""

from __future__ import annotations

import httpx

from tests.catalog_helpers import make_ingredient
from tests.geo_helpers import NEAR_A, make_home_base
from tests.pricebook_helpers import make_product, shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_posted_prices import post_listing_price
from tests.test_recipe_costing import cost, indexed, lines_by_name, market

BOWL = "Serve @moon barley{200%g}(or fern barley or oat groats).\n"


async def bag(client: httpx.AsyncClient, ingredient: str) -> dict:
    return await make_product(client, ingredient, f"{ingredient} bag", pack_qty="1", pack_unit="kg")


async def the_line(client: httpx.AsyncClient, recipe: dict) -> dict:
    return lines_by_name(await cost(client, recipe["id"]))["moon barley"]


async def test_an_alternative_prices_the_line_only_while_the_main_has_no_price(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await market(admin_client)
    main = await bag(admin_client, "Moon barley")
    fern = await bag(admin_client, "Fern barley")
    recipe = await indexed(admin_client, recipes_repo, "bowl.cook", BOWL)
    line = await the_line(admin_client, recipe)
    assert line["status"] == "unpriced" and line["alternative"] is None

    # The alternative's first price reaches the recipe with no rescan (the trigger).
    await shelf(admin_client, fern["id"], loc["id"], "4.00")
    line = await the_line(admin_client, recipe)
    assert (line["status"], line["consumed_cost"]) == ("priced", "0.8000")
    assert line["alternative"] == "Fern barley"
    assert line["price"]["product_name"] == "Fern barley bag"
    # The line still names its own ingredient.
    assert line["line"]["ingredient_name"] == "Moon barley"

    # A dearer price of the main ingredient still wins.
    await shelf(admin_client, main["id"], loc["id"], "6.00")
    line = await the_line(admin_client, recipe)
    assert (line["consumed_cost"], line["alternative"]) == ("1.2000", None)


async def test_an_alternative_is_measured_by_its_own_cut(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await market(admin_client)
    await bag(admin_client, "Moon barley")
    fern = await bag(admin_client, "Fern barley")
    await shelf(admin_client, fern["id"], loc["id"], "4.00")
    for label, grams in (("cup, diced", "200"), ("cup, shredded", "100")):
        r = await admin_client.post(
            f"/api/v1/ingredients/{fern['ingredient']['id']}/measures",
            json={"label": label, "canonical_qty": grams, "source": "manual"},
        )
        assert r.status_code == 201, r.text
    text = "Serve @moon barley{1%cup}(diced; or fern barley, shredded).\n"
    recipe = await indexed(admin_client, recipes_repo, "cut.cook", text)
    line = await the_line(admin_client, recipe)
    assert (line["alternative"], line["quantity"]["canonical_qty"]) == ("Fern barley", "100")
    assert line["consumed_cost"] == "0.4000"


async def test_a_real_price_of_a_later_alternative_beats_a_posted_one(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await market(admin_client)
    await bag(admin_client, "Moon barley")
    fern = await bag(admin_client, "Fern barley")
    oats = await bag(admin_client, "Oat groats")
    await post_listing_price(loc, fern, "1.00")
    recipe = await indexed(admin_client, recipes_repo, "bowl.cook", BOWL)
    line = await the_line(admin_client, recipe)
    assert (line["status"], line["alternative"]) == ("posted", "Fern barley")
    await shelf(admin_client, oats["id"], loc["id"], "4.00")
    line = await the_line(admin_client, recipe)
    assert (line["status"], line["alternative"]) == ("priced", "Oat groats")


async def test_a_main_ingredients_posted_price_beats_an_alternatives_real_one(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await market(admin_client)
    main = await bag(admin_client, "Moon barley")
    fern = await bag(admin_client, "Fern barley")
    await post_listing_price(loc, main, "1.00")
    await shelf(admin_client, fern["id"], loc["id"], "4.00")
    recipe = await indexed(admin_client, recipes_repo, "bowl.cook", BOWL)
    line = await the_line(admin_client, recipe)
    assert (line["status"], line["alternative"]) == ("posted", None)


async def test_lines_that_never_take_an_alternative(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await market(admin_client)
    main = await bag(admin_client, "Moon barley")
    fern = await bag(admin_client, "Fern barley")
    await shelf(admin_client, fern["id"], loc["id"], "4.00")
    # Its own amount: the line's 200 g is not the alternative's.
    own = await indexed(
        admin_client, recipes_repo, "own.cook", "Serve @moon barley{200%g}(or 50 g fern barley).\n"
    )
    assert (await the_line(admin_client, own))["status"] == "unpriced"
    # No ingredient yet: a person resolves the name first.
    unknown = await indexed(
        admin_client, recipes_repo, "unknown.cook", "Serve @dragon root{200%g}(or fern barley).\n"
    )
    [line] = (await cost(admin_client, unknown["id"]))["lines"]
    assert line["status"] == "unmapped"
    # Pinned: the person named the product.
    pinned = await indexed(admin_client, recipes_repo, "bowl.cook", BOWL)
    assert (await the_line(admin_client, pinned))["status"] == "priced"
    r = await admin_client.put(
        f"/api/v1/recipes/{pinned['id']}/pins/moon barley", json={"product_id": main["id"]}
    )
    assert r.status_code == 200, r.text
    assert (await the_line(admin_client, pinned))["status"] == "unpriced"


async def test_a_priced_main_that_cannot_convert_keeps_its_failure(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await market(admin_client)
    main = await bag(admin_client, "Moon barley")
    fern = await make_product(
        admin_client, "Fern milk", "Fern carton", canonical_unit="ml", pack_qty="1", pack_unit="l"
    )
    await shelf(admin_client, fern["id"], loc["id"], "4.00")
    text = "Serve @moon barley{200%ml}(or fern milk).\n"
    recipe = await indexed(admin_client, recipes_repo, "cup.cook", text)
    # No price at all, so the alternative takes it, in its own unit.
    line = await the_line(admin_client, recipe)
    assert (line["status"], line["alternative"]) == ("priced", "Fern milk")
    assert line["quantity"]["canonical_unit"] == "ml"
    await shelf(admin_client, main["id"], loc["id"], "4.00")
    line = await the_line(admin_client, recipe)
    assert (line["status"], line["failure_code"]) == ("unconvertible", "no_density")


async def test_the_shopping_list_says_which_amount_an_alternative_may_replace(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    kitchen = await make_home_base(admin_client, "Harbor kitchen", NEAR_A)
    await make_ingredient(admin_client, "Moon barley")

    async def add(path: str, text: str, scale: str) -> dict:
        recipe = await indexed(admin_client, recipes_repo, path, text)
        r = await admin_client.post(
            "/api/v1/plan/list/items/from-recipe",
            json={"home_base_id": kitchen["id"], "recipe_id": recipe["id"], "scale": scale},
        )
        assert r.status_code == 200, r.text
        [item] = r.json()["list"]["unchecked"]
        assert item["ingredient"]["name"] == "Moon barley"
        return item

    item = await add("bowl.cook", BOWL, "2")
    assert item["note"] == "or fern barley or oat groats for 400 g"
    # A plain line folds in and leaves the note alone; an alternative with its own
    # amount says how many times it is needed.
    text = "Serve @moon barley{300%g}, then @moon barley{200%g}(or 50 g fern barley).\n"
    item = await add("both.cook", text, "2")
    assert item["amounts"][0]["amount"] == "1400"
    assert item["note"] == (
        "or fern barley or oat groats for 400 g; or 50 g fern barley ×2 for 400 g"
    )
