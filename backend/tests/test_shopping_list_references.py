"""A recipe put on a shopping list brings the ingredients of the recipes it refers to
(17, 4A; #604). Every name is invented; the arithmetic is hand-computed."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from app.services import recipe_expand
from tests import geo_helpers as gh
from tests.catalog_helpers import make_ingredient, make_product
from tests.geo_helpers import NEAR_A, make_home_base
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_recipe_cost_sources import made_by
from tests.test_shopping_lists import from_recipe, indexed

clean_geo = gh.clean_geo

SYRUP = "---\ntitle: Lantern syrup\nyield: 500 ml\n---\nWarm @thyme{200%g} in @water{1%cup}.\n"


@pytest.fixture
async def kitchen(admin_client: httpx.AsyncClient) -> dict:
    for name in ("Thyme", "Barley"):
        await make_ingredient(admin_client, name)
    return await make_home_base(admin_client, "Harbor kitchen", NEAR_A)


def amounts(out: dict) -> dict[str, list[tuple[Decimal, str]]]:
    return {
        (i["ingredient"] or i["product"])["name"]: [
            (Decimal(a["amount"]), a["unit"]) for a in i["amounts"]
        ]
        for i in out["list"]["unchecked"]
    }


async def test_the_share_of_a_batch_is_added_at_any_depth_and_folds_in(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
):
    # 100 ml of 500 ml of syrup is 1/5 of its 200 g; 50 ml of 200 ml of mix is 1/4,
    # so 25 ml of syrup, 1/20 of it.
    await indexed(admin_client, recipes_repo, "basics/lantern-syrup.cook", SYRUP)
    mix = (
        "---\ntitle: Harbor mix\nyield: 200 ml\n---\n"
        "Stir @./lantern-syrup{100%ml} with @barley{40%g}.\n"
    )
    await indexed(admin_client, recipes_repo, "basics/harbor-mix.cook", mix)
    drink = await indexed(
        admin_client,
        recipes_repo,
        "harbor-sour.cook",
        "Shake @./basics/lantern-syrup{50-100%ml}, @./basics/harbor-mix{50%ml} and @thyme{3%g}.\n",
    )
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert out["skipped"] == []
    assert amounts(out) == {
        "Thyme": [(Decimal(40 + 10 + 3), "g")],
        "Barley": [(Decimal(10), "g")],
    }
    # The items are the drink's, so adding it again asks, and Replace takes them all.
    again = await from_recipe(admin_client, kitchen, drink["id"], scale="2")
    assert again["already_on_list"] is True and again["existing_items"] == 2
    out = await from_recipe(admin_client, kitchen, drink["id"], scale="2", replace=True)
    assert amounts(out)["Thyme"] == [(Decimal(106), "g")]


async def test_a_recipe_reached_many_ways_is_read_once(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    # Each level uses the next twice, all of it: 2 × 2 × 2 batches of the last.
    head = "---\ntitle: Level {0}\nyield: 100 ml\n---\n"
    recipes_repo.write("l3.cook", head.format(3) + "Warm @thyme{1%g}.\n")
    for n in (2, 1):
        twice = f"Stir @./l{n + 1}{{100%ml}} and @./l{n + 1}{{100%ml}}.\n"
        recipes_repo.write(f"l{n}.cook", head.format(n) + twice)
    top = await indexed(
        admin_client, recipes_repo, "l0.cook", "Stir @./l1{100%ml} and @./l1{100%ml}.\n"
    )
    read: list[object] = []
    once = recipe_expand._read
    monkeypatch.setattr(
        recipe_expand, "_read", lambda db, recipe_id: read.append(recipe_id) or once(db, recipe_id)
    )
    out = await from_recipe(admin_client, kitchen, top["id"])
    assert amounts(out) == {"Thyme": [(Decimal(8), "g")]}
    assert len(read) == len(set(read)) == 4


async def test_a_repeating_share_is_kept_to_six_figures(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
):
    text = SYRUP.replace("500 ml", "300 ml")
    await indexed(admin_client, recipes_repo, "lantern-syrup.cook", text)
    drink = await indexed(
        admin_client, recipes_repo, "sour.cook", "Shake @./lantern-syrup{100%ml}.\n"
    )
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert amounts(out) == {"Thyme": [(Decimal("66.6667"), "g")]}


async def test_the_source_recipe_s_own_pin_chooses_the_product(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
):
    wild = await make_ingredient(admin_client, "Dates", canonical_unit="each")
    box = await make_product(admin_client, wild["id"], "Dates box", pack_qty="20", pack_unit="each")
    syrup = await indexed(
        admin_client,
        recipes_repo,
        "date-syrup.cook",
        "---\ntitle: Date syrup\nyield: 500 ml\n---\nBoil @dates{10}.\n",
    )
    r = await admin_client.put(
        f"/api/v1/recipes/{syrup['id']}/pins/dates", json={"product_id": box["id"]}
    )
    assert r.status_code == 200, r.text
    drink = await indexed(admin_client, recipes_repo, "sour.cook", "Shake @./date-syrup{100%ml}.\n")
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert amounts(out) == {"Dates box": [(Decimal(2), "each")]}


@pytest.mark.parametrize(
    ("source", "used", "problem"),
    [
        (None, "{10%ml}", "no_recipe"),
        (SYRUP.replace("yield: 500 ml\n", ""), "{10%ml}", "no_yield"),
        (SYRUP.replace("500 ml", "12 pieces"), "{10%ml}", "bad_yield"),
        (SYRUP, "{10%g}", "yield_unit"),
        (SYRUP, "{}", "no_quantity"),
        (SYRUP, "{0%ml}", "no_quantity"),
    ],
)
async def test_a_share_that_cannot_be_worked_out_is_skipped_and_says_why(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
    source: str | None,
    used: str,
    problem: str,
):
    if source is not None:
        await indexed(admin_client, recipes_repo, "lantern-syrup.cook", source)
    drink = await indexed(
        admin_client,
        recipes_repo,
        "sour.cook",
        f"Shake @./lantern-syrup{used} with @barley{{10%g}}.\n",
    )
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert out["skipped"] == [
        {
            "raw_name": "lantern-syrup",
            "reason": "recipe",
            "recipe_title": "Lantern syrup" if source is not None else None,
            "problem": problem,
        }
    ]
    assert amounts(out) == {"Barley": [(Decimal(10), "g")]}


async def test_a_cycle_ends_where_it_closes_and_a_reference_is_never_pinned(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
):
    text = "---\ntitle: {}\nyield: 100 ml\n---\nStir @./{}{{50%ml}} with @barley{{10%g}}.\n"
    await indexed(admin_client, recipes_repo, "one.cook", text.format("One", "two"))
    two = await indexed(admin_client, recipes_repo, "two.cook", text.format("Two", "one"))
    out = await from_recipe(admin_client, kitchen, two["id"])
    assert [(s["recipe_title"], s["problem"]) for s in out["skipped"]] == [("Two", "cycle")]
    assert amounts(out) == {"Barley": [(Decimal(15), "g")]}

    thyme = await make_product(
        admin_client,
        (await make_ingredient(admin_client, "Dill"))["id"],
        "Dill jar",
        pack_qty="20",
        pack_unit="g",
    )
    detail = (await admin_client.get(f"/api/v1/recipes/{two['id']}")).json()
    [line] = [i for i in detail["ingredients"] if i["resolution"] == "recipe"]
    r = await admin_client.put(
        f"/api/v1/recipes/{two['id']}/pins/{line['name_norm']}", json={"product_id": thyme["id"]}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "line_unresolved"


# --- things you make, written by name (#606) ------------------------------------------------


@pytest.fixture
async def syrup(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    recipes_repo: TempRepo,  # noqa: F811
) -> dict:
    """Lantern syrup, which the recipe of that name makes: 500 ml from 200 g of thyme."""
    made = await make_ingredient(admin_client, "Lantern syrup", canonical_unit="ml")
    await indexed(admin_client, recipes_repo, "lantern-syrup.cook", SYRUP)
    await made_by("Lantern syrup", "lantern-syrup.cook")
    return made


async def test_an_ingredient_you_make_brings_its_recipe_s_ingredients(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    syrup: dict,
    recipes_repo: TempRepo,  # noqa: F811
):
    # By name, and inside a recipe referred to: 1/5 of 200 g, and 1/2 of 1/5.
    mix = "---\ntitle: Harbor mix\nyield: 200 ml\n---\nStir @lantern syrup{100%ml}.\n"
    await indexed(admin_client, recipes_repo, "harbor-mix.cook", mix)
    drink = await indexed(
        admin_client,
        recipes_repo,
        "sour.cook",
        "Shake @lantern syrup{100%ml} with @./harbor-mix{100%ml}.\n",
    )
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert out["skipped"] == []
    assert amounts(out) == {"Thyme": [(Decimal(60), "g")]}


async def test_one_you_can_buy_is_listed_by_name(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    syrup: dict,
    owner_conn,
    recipes_repo: TempRepo,  # noqa: F811
):
    text = "Shake @lantern syrup{100%ml}.\n"
    drink = await indexed(admin_client, recipes_repo, "sour.cook", text)
    by_name = {"Lantern syrup": [(Decimal(100), "ml")]}
    kind = await make_ingredient(admin_client, "Amber lantern syrup", canonical_unit="ml")
    await make_product(admin_client, kind["id"], "Amber bottle", pack_qty="250", pack_unit="ml")

    async def listed() -> dict:
        return amounts(await from_recipe(admin_client, kitchen, drink["id"], replace=True))

    assert await listed() == {"Thyme": [(Decimal(40), "g")]}
    await owner_conn.execute(
        "UPDATE ingredient SET parent_id = $1 WHERE id = $2", syrup["id"], kind["id"]
    )
    assert await listed() == by_name  # a kind of it is sold
    await owner_conn.execute("UPDATE product SET active = false")
    assert await listed() == {"Thyme": [(Decimal(40), "g")]}
    bottle = await make_product(
        admin_client, syrup["id"], "Lantern bottle", pack_qty="250", pack_unit="ml"
    )
    assert await listed() == by_name
    # A pin chooses the bottle even once it is turned off.
    r = await admin_client.put(
        f"/api/v1/recipes/{drink['id']}/pins/lantern syrup", json={"product_id": bottle["id"]}
    )
    assert r.status_code == 200, r.text
    await owner_conn.execute("UPDATE product SET active = false")
    assert await listed() == {"Lantern bottle": [(Decimal(100), "ml")]}


@pytest.mark.parametrize(
    ("source", "used", "listed"),
    [
        (SYRUP.replace("yield: 500 ml\n", ""), "{100%ml}", [(Decimal(100), "ml")]),
        (SYRUP, "{100%g}", [(Decimal(100), "g")]),  # no density
        (SYRUP, "{}", []),
        (SYRUP.replace("@thyme{200%g}", "@lantern syrup{200%ml}"), "{100%ml}", None),
    ],
)
async def test_one_that_cannot_be_followed_stays_by_name(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    syrup: dict,
    recipes_repo: TempRepo,  # noqa: F811
    source: str,
    used: str,
    listed: list | None,
):
    await indexed(admin_client, recipes_repo, "lantern-syrup.cook", source)
    drink = await indexed(admin_client, recipes_repo, "sour.cook", f"Shake @lantern syrup{used}.\n")
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert out["skipped"] == []
    # The last one makes itself from itself: 1/5 of a batch, which uses 200 ml of it.
    expected = [(Decimal(40), "ml")] if listed is None else listed
    assert amounts(out) == {"Lantern syrup": expected}


async def test_a_density_converts_the_share(
    admin_client: httpx.AsyncClient,
    kitchen: dict,
    syrup: dict,
    owner_conn,
    recipes_repo: TempRepo,  # noqa: F811
):
    # 125 g at 1.25 g/ml is 100 ml of the 500: 1/5 of 200 g.
    await owner_conn.execute(
        "UPDATE ingredient SET density_g_per_ml = 1.25, density_source = 'manual',"
        " density_confirmed = true WHERE id = $1",
        syrup["id"],
    )
    drink = await indexed(admin_client, recipes_repo, "sour.cook", "Shake @lantern syrup{125%g}.\n")
    out = await from_recipe(admin_client, kitchen, drink["id"])
    assert amounts(out) == {"Thyme": [(Decimal(40), "g")]}
