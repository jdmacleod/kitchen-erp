"""Dinner this week (22, 5B.1 to 5B.9). Recipes, foods and shops are invented."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import asyncpg
import httpx
import pytest

from app.recipes.dinner import Line, Source, group, needs
from app.recipes.times import minutes
from tests.catalog_helpers import make_ingredient, make_product
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_at_home_answer import home, say  # noqa: F401
from tests.test_phone_copy import rescan

DINNER = "/api/v1/dinner"
LIST = "/api/v1/plan/list"

STEW = "---\ntitle: Kelp stew\ntags: [quick]\ntime: 25 minutes\n---\n\n@kelp{200%g}, @leek{2}.\n"
PIE = "---\ntitle: Leek pie\n---\n\n@leek{3}, @quince{1}, @rye flour{200%g}.\n"
BROTH = "---\ntitle: Quince broth\n---\n\n@quince{2}, @sorrel{1}, @dragon root{1}.\n"
FIZZ = "---\ntitle: Plum fizz\n---\n\n@plum{1}.\n"


# --- the rules ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "takes"),
    [
        ("45 minutes", 45),
        ("1 hour 5 minutes", 65),
        ("8-10 minutes", 10),
        ("prep: 10 min, cook: 1 hour, 5 min", 75),
        ("overnight", None),
        ("1 hour, plus chilling", None),
        ("1 1/2 hours", None),
        ("0 minutes", None),
        (None, None),
    ],
)
def test_time_is_read_whole_or_not_at_all(said: str | None, takes: int | None):
    assert minutes(said) == takes


@pytest.mark.parametrize(
    ("missing", "unsure", "where"),
    [(0, 0, "ready"), (0, 1, "check"), (1, 0, "one"), (1, 5, "one"), (2, 0, "two"), (3, 0, "more")],
)
def test_groups(missing: int, unsure: int, where: str):
    assert group(missing, unsure) == where


def test_a_recipe_inside_another_brings_its_ingredients_and_a_loop_ends():
    pie, paste, loop = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    flour, plum, paste_food = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sources = {
        pie: Source(
            [
                Line("flour", "alias", flour),
                Line("./paste", "recipe", ref_recipe_id=paste),
                Line("plum paste", "alias", paste_food, made_by=paste),
                Line("./loop", "recipe", ref_recipe_id=loop),
                Line("salt", "negligible"),
                Line("dragon root", "unmatched"),
            ]
        ),
        paste: Source([Line("plum", "alias", plum)], has_yield=True),
        loop: Source([Line("./pie", "recipe", ref_recipe_id=pie)], has_yield=True),
    }
    found = needs(pie, sources)
    assert list(found.ingredients) == [flour, plum]
    assert list(found.unknown) == ["./pie", "dragon root"]
    # Without a yield its share can't be worked out: bought by name, or not known.
    sources[paste] = Source([Line("plum", "alias", plum)])
    found = needs(pie, sources)
    assert list(found.ingredients) == [flour, paste_food]
    assert "./paste" in found.unknown


# --- over HTTP ----------------------------------------------------------------------


@dataclass
class World:
    here: str
    there: str
    food: dict[str, dict[str, Any]]
    recipe: dict[str, str]
    buy: Callable[..., Awaitable[None]]


@pytest.fixture
async def world(admin_client, home, recipes_repo: TempRepo) -> World:  # noqa: F811
    here, there, buy = home
    food = {
        n: await make_ingredient(admin_client, n)
        for n in ("kelp", "leek", "quince", "sorrel", "rye flour", "plum")
    }
    recipes_repo.write("mains/kelp-stew.cook", STEW)
    recipes_repo.write("mains/leek-pie.cook", PIE)
    recipes_repo.write("soups/quince-broth.cook", BROTH)
    recipes_repo.write("drinks/plum-fizz.cook", FIZZ)
    recipes_repo.commit("one")
    await rescan(admin_client)
    listed = (await admin_client.get("/api/v1/recipes")).json()["items"]

    async def bring(name: str, days_ago: int = 1, **kw: Any) -> None:
        await buy(
            await make_product(admin_client, food[name]["id"], f"{name} pack"), days_ago, **kw
        )

    return World(here, there, food, {r["title"]: r["id"] for r in listed}, bring)


async def page(client: httpx.AsyncClient, kitchen: str, **params: Any) -> dict[str, Any]:
    r = await client.get(DINNER, params={"home_base_id": kitchen, **params})
    assert r.status_code == 200, r.text
    return r.json()


def titles(out: dict[str, Any]) -> dict[str, list[str]]:
    return {g: [r["title"] for r in rows] for g, rows in out["groups"].items() if rows}


async def pick(client: httpx.AsyncClient, kitchen: str, recipe_id: str) -> dict[str, Any]:
    r = await client.post(f"{DINNER}/picks", json={"home_base_id": kitchen, "recipe_id": recipe_id})
    assert r.status_code == 201, r.text
    return r.json()


async def to_buy(client: httpx.AsyncClient, kitchen: str) -> dict[str, list[dict[str, str]]]:
    r = await client.get(LIST, params={"home_base_id": kitchen})
    return {i["ingredient"]["name"]: i["amounts"] for i in r.json()["unchecked"]}


async def test_the_groups_name_what_is_missing_and_what_to_check(admin_client, world: World):
    await world.buy("kelp")
    await world.buy("leek", days_ago=40)  # past half of its 60 days: maybe
    await world.buy("quince", days_ago=90)  # past all of them: unlikely
    out = await page(admin_client, world.here)
    assert titles(out) == {"check": ["Kelp stew"], "one": ["Leek pie", "Quince broth"]}
    [stew] = out["groups"]["check"]
    assert [i["name"] for i in stew["check"]] == ["leek"] and stew["missing"] == []
    assert stew["check"][0]["reason"] == "Keeps about 60 days; last bought 40 days ago"
    pie = next(r for r in out["groups"]["one"] if r["title"] == "Leek pie")
    assert [i["name"] for i in pie["missing"]] == ["rye flour"]
    assert {i["name"] for i in pie["check"]} == {"leek", "quince"}  # unlikely is to check
    broth = next(r for r in out["groups"]["one"] if r["title"] == "Quince broth")
    assert broth["unknown"] == ["dragon root"]


async def test_an_unmatched_ingredient_is_never_in_the_first_group(admin_client, world: World):
    for name in ("quince", "sorrel", "kelp", "leek"):
        await world.buy(name)
    assert titles(await page(admin_client, world.here)) == {
        "ready": ["Kelp stew"],
        "check": ["Quince broth"],
        "one": ["Leek pie"],
    }


async def test_filters(admin_client, world: World):
    await world.buy("kelp")
    await world.buy("plum")
    out = await page(admin_client, world.here)
    assert "Plum fizz" not in str(out)  # drinks are not where dinner starts
    assert [f["path"] for f in out["folders"] if f["chosen"]] == ["mains", "soups"]
    assert titles(await page(admin_client, world.here, folder=""))["ready"] == ["Plum fizz"]
    assert titles(await page(admin_client, world.here, folder="drinks")) == {"ready": ["Plum fizz"]}
    assert titles(await page(admin_client, world.here, tag="Quick")) == {"one": ["Kelp stew"]}
    out = await page(admin_client, world.here, max_minutes=30)
    assert titles(out) == {"one": ["Kelp stew"]} and out["no_time"] == 2
    assert titles(await page(admin_client, world.here, max_minutes=20)) == {}


async def test_picking_adds_what_is_missing_once_and_names_the_rest(admin_client, world: World):
    await world.buy("leek")
    await world.buy("quince", days_ago=40)
    pie = world.recipe["Leek pie"]
    made = await pick(admin_client, world.here, pie)
    assert {i["name"]: (i["standing"], i["on_list"]) for i in made["ingredients"]} == {
        "leek": ("have", None),
        "quince": ("check", None),
        "rye flour": ("missing", "to_buy"),
    }
    assert made["ingredients"][0]["reason"].startswith("Keeps about 60 days")
    before = await to_buy(admin_client, world.here)
    assert list(before) == ["rye flour"]
    assert (await pick(admin_client, world.here, pie))["id"] == made["id"]
    assert await to_buy(admin_client, world.here) == before
    out = await page(admin_client, world.here)
    assert [p["title"] for p in out["picks"]] == ["Leek pie"]
    assert "Leek pie" not in str(titles(out))
    # One tap adds one that was left off, and only once.
    for _ in range(2):
        r = await admin_client.post(
            f"{DINNER}/picks/{made['id']}/list",
            json={"ingredient_ids": [world.food["quince"]["id"]]},
        )
        assert r.status_code == 200, r.text
    amounts = (await to_buy(admin_client, world.here))["quince"]
    assert [a["amount"] for a in amounts] == ["1"]


async def test_two_people_at_once_make_one_pick(admin_client, world: World, owner_conn):
    body = {"home_base_id": world.here, "recipe_id": world.recipe["Leek pie"]}
    await admin_client.get(LIST, params={"home_base_id": world.here})
    both = await asyncio.gather(*(admin_client.post(f"{DINNER}/picks", json=body) for _ in "ab"))
    assert [r.status_code for r in both] == [201, 201]
    assert both[0].json()["id"] == both[1].json()["id"]
    assert await owner_conn.fetchval("SELECT count(*) FROM dinner_pick") == 1
    assert [a["amount"] for a in (await to_buy(admin_client, world.here))["leek"]] == ["3"]


async def test_taking_it_off_removes_only_what_it_alone_added(admin_client, world: World):
    pie = await pick(admin_client, world.here, world.recipe["Leek pie"])  # leek, quince, rye
    await pick(admin_client, world.here, world.recipe["Kelp stew"])  # kelp, and more leek
    items = (await admin_client.get(LIST, params={"home_base_id": world.here})).json()["unchecked"]
    rye = next(i for i in items if i["ingredient"]["name"] == "rye flour")
    await admin_client.post(f"/api/v1/plan/list/items/{rye['id']}/check")
    r = await admin_client.delete(f"{DINNER}/picks/{pie['id']}")
    assert r.status_code == 204, r.text
    after = (await admin_client.get(LIST, params={"home_base_id": world.here})).json()
    assert {i["ingredient"]["name"] for i in after["unchecked"]} == {"leek", "kelp"}
    assert [i["ingredient"]["name"] for i in after["checked"]] == ["rye flour"]
    assert (await admin_client.delete(f"{DINNER}/picks/{pie['id']}")).status_code == 404


async def test_what_was_on_the_list_before_the_pick_stays(admin_client, world: World):
    body = {"home_base_id": world.here, "recipe_id": world.recipe["Leek pie"]}
    r = await admin_client.post("/api/v1/plan/list/items/from-recipe", json=body)
    assert r.json()["added"] == 3  # from its own page it still adds every line (5B.4)
    made = await pick(admin_client, world.here, world.recipe["Leek pie"])
    await admin_client.delete(f"{DINNER}/picks/{made['id']}")
    assert len(await to_buy(admin_client, world.here)) == 3


async def test_from_recipe_can_leave_ingredients_off(admin_client, world: World):
    body = {
        "home_base_id": world.here,
        "recipe_id": world.recipe["Leek pie"],
        "leave_off": [world.food["leek"]["id"]],
    }
    r = await admin_client.post("/api/v1/plan/list/items/from-recipe", json=body)
    assert r.status_code == 200 and r.json()["added"] == 2
    assert set(await to_buy(admin_client, world.here)) == {"quince", "rye flour"}


async def test_cooked_twice_in_a_day_is_once_and_changes_no_guess(
    admin_client, world: World, owner_conn: asyncpg.Connection
):
    await world.buy("leek")
    stew = world.recipe["Kelp stew"]
    made = await pick(admin_client, world.here, stew)
    before = (await admin_client.get("/api/v1/at-home", params={"home_base_id": world.here})).json()
    body = {"home_base_id": world.here, "recipe_id": stew}
    done = [(await admin_client.post(f"{DINNER}/cooked", json=body)).json() for _ in "ab"]
    assert done[0]["id"] == done[1]["id"]
    after = (await admin_client.get("/api/v1/at-home", params={"home_base_id": world.here})).json()
    assert after == before
    out = await page(admin_client, world.here)
    assert out["picks"] == [] and out["groups"]["one"][0]["last_cooked"] == done[0]["cooked_on"]
    assert "Kelp stew" not in str(titles(await page(admin_client, world.here, not_cooked_days=14)))
    # Undo brings the pick back.
    assert (await admin_client.delete(f"{DINNER}/cooked/{done[0]['id']}")).status_code == 204
    assert [p["id"] for p in (await page(admin_client, world.here))["picks"]] == [made["id"]]
    assert await owner_conn.fetchval("SELECT count(*) FROM recipe_cooked") == 0


async def test_a_pick_leaves_after_two_weeks_and_can_be_picked_again(
    admin_client, world: World, owner_conn
):
    old = await pick(admin_client, world.here, world.recipe["Kelp stew"])
    await owner_conn.execute("UPDATE dinner_pick SET picked_at = now() - interval '15 days'")
    assert (await page(admin_client, world.here))["picks"] == []
    again = await pick(admin_client, world.here, world.recipe["Kelp stew"])
    assert again["id"] != old["id"]
    assert [a["amount"] for a in (await to_buy(admin_client, world.here))["leek"]] == ["2"]


async def test_each_kitchen_has_its_own_guess_picks_and_list(admin_client, world: World):
    await world.buy("kelp")
    await world.buy("leek")
    await pick(admin_client, world.here, world.recipe["Leek pie"])
    here, there = [await page(admin_client, k) for k in (world.here, world.there)]
    assert titles(here)["ready"] == ["Kelp stew"] and len(here["picks"]) == 1
    assert "ready" not in titles(there) and there["picks"] == []
    assert await to_buy(admin_client, world.there) == {}


async def test_with_no_purchases_it_starts_from_chosen_ingredients(admin_client, world: World):
    out = await page(admin_client, world.here)
    assert out["has_purchases"] is False
    out = await page(admin_client, world.here, using=world.food["leek"]["id"])
    assert titles(out) == {"one": ["Kelp stew"], "two": ["Leek pie"]}
    assert "leek" not in [i["name"] for i in out["groups"]["one"][0]["missing"]]


async def test_a_kind_of_it_will_do(admin_client, world: World, owner_conn):
    await world.buy("leek")
    baby = await make_ingredient(admin_client, "ribbon kelp")
    await owner_conn.execute(
        "UPDATE ingredient SET parent_id = $1 WHERE id = $2",
        uuid.UUID(world.food["kelp"]["id"]),
        uuid.UUID(baby["id"]),
    )
    world.food["ribbon kelp"] = baby
    await world.buy("ribbon kelp")
    assert titles(await page(admin_client, world.here))["ready"] == ["Kelp stew"]
    # What a person says of kelp itself comes first.
    await say(admin_client, world.here, world.food["kelp"], "out")
    assert titles(await page(admin_client, world.here))["one"][0] == "Kelp stew"


async def test_the_migration_goes_back(owner_conn: asyncpg.Connection):
    from tests.conftest import run_alembic

    try:
        assert run_alembic("downgrade", "0086").returncode == 0
        assert await owner_conn.fetchval("SELECT to_regclass('dinner_pick')") is None
    finally:
        assert run_alembic("upgrade", "head").returncode == 0
