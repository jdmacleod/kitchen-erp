"""The copy the phone carries (docs/spec/21, 6E.6, 6E.7 and the staples of 6E).
Recipes and ingredients are invented."""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg
import httpx
import pytest

from app.models import Ingredient
from app.services.phone_copy import assumed_staple, credit
from tests.catalog_helpers import make_ingredient
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_scopes import token

RECIPES = "/api/v1/phone/recipes"
INGREDIENTS = "/api/v1/phone/ingredients"

SYRUP = "---\ntitle: Plum syrup\nyield: 500%ml\n---\n\nSimmer @plums{1%kg}.\n"
NOODLES = """---
title: Glowworm noodles
servings: 2
tags: [dinner, quick]
time:
  prep: 10 min
  cook: 8 min
source: Wren Abernathy, https://recipes.example/glowworm.
---

Boil @rice noodles{200%g}(the thin ones) for ~{8%minutes}.

> Keep a cup of the water.

= Sauce

Whisk @tamari{1-2%tbsp} with @../basics/plum-syrup{1%tbsp}.
"""
BROKEN = "---\ntitle: Torn\n---\n\nStir in @oil{.\n"


async def rescan(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/v1/recipes/rescan")
    assert r.status_code == 200, r.text


async def read(client: httpx.AsyncClient, path: str) -> list[dict[str, Any]]:
    r = await client.get(path)
    assert r.status_code == 200, r.text
    return r.json()["items"]


@pytest.fixture
async def collection(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
) -> TempRepo:
    recipes_repo.write("basics/plum-syrup.cook", SYRUP)
    recipes_repo.write("noodles/glowworm.cook", NOODLES)
    recipes_repo.write("torn.cook", BROKEN)
    recipes_repo.commit("one")
    await make_ingredient(admin_client, "tamari")
    await rescan(admin_client)
    return recipes_repo


async def test_a_recipe_comes_whole_with_its_lines_steps_and_credit(
    admin_client: httpx.AsyncClient, collection: TempRepo
):
    syrup, noodles = await read(admin_client, RECIPES)  # the torn one is left out

    assert (syrup["title"], syrup["makes"]) == ("Plum syrup", "500%ml")
    assert noodles["path"] == "noodles/glowworm.cook"
    assert (noodles["servings"], noodles["tags"]) == ("2", ["dinner", "quick"])
    assert noodles["time"] == "prep: 10 min, cook: 8 min"
    assert noodles["source"] == "Wren Abernathy"
    assert noodles["source_url"] == "https://recipes.example/glowworm"
    rice, tamari, ref = noodles["lines"]
    assert (rice["raw_name"], rice["qty"], rice["unit_text"]) == ("rice noodles", "200", "g")
    assert (rice["note"], rice["resolution"]) == ("the thin ones", "unmatched")
    assert (tamari["qty"], tamari["qty_high"], tamari["section"]) == ("1", "2", "Sauce")
    assert tamari["ingredient_id"] is not None
    assert ref["ref_recipe_id"] == syrup["id"]
    boil, keep = noodles["body"][0]["steps"]
    assert [i["t"] for i in boil] == ["text", "ingredient", "text", "timer", "text"]
    assert keep == [{"t": "note", "v": "Keep a cup of the water."}]
    used = [i for i in noodles["body"][1]["steps"][0] if i["t"] == "ingredient"]
    assert used[1]["recipe_id"] == syrup["id"]


async def test_notes_kept_in_the_app_are_not_sent(
    admin_client: httpx.AsyncClient, collection: TempRepo, owner_conn: asyncpg.Connection
):
    await owner_conn.execute("UPDATE recipe SET notes = 'Too sweet for Ann'")
    assert "Too sweet" not in (await admin_client.get(RECIPES)).text


async def test_a_changed_recipe_resends_the_recipes_only(
    admin_client: httpx.AsyncClient, collection: TempRepo
):
    """6E.6."""

    async def status(path: str, etag: str) -> int:
        return (await admin_client.get(path, headers={"If-None-Match": etag})).status_code

    tags = {p: (await admin_client.get(p)).headers["ETag"] for p in (RECIPES, INGREDIENTS)}
    assert [await status(p, t) for p, t in tags.items()] == [304, 304]

    collection.edit("noodles/glowworm.cook", "\nServe hot.\n")
    await rescan(admin_client)
    assert await status(RECIPES, tags[RECIPES]) == 200
    assert await status(INGREDIENTS, tags[INGREDIENTS]) == 304


async def test_only_a_phone_given_the_kitchen_may_read_it(admin_client: httpx.AsyncClient):
    """6E.7: a phone connected before this slice still sends receipts, and reads no more."""
    capture = await token(admin_client, "receipts:capture")
    both = await token(admin_client, "receipts:capture", "kitchen:read")
    admin_client.cookies.clear()
    for path in (RECIPES, INGREDIENTS):
        refused = await admin_client.get(path, headers=capture)
        assert refused.status_code == 403
        assert refused.json()["error"]["details"] == {"required": "kitchen:read"}
        assert (await admin_client.get(path, headers=both)).status_code == 200
    stores = await admin_client.get("/api/v1/capture/stores", headers=both)
    assert stores.status_code == 200


async def test_ingredients_carry_their_kind_category_and_spellings(
    admin_client: httpx.AsyncClient,
):
    fish = await make_ingredient(admin_client, "fish", category="seafood")
    salmon = await make_ingredient(admin_client, "salmon", category="seafood")
    r = await admin_client.put(
        f"/api/v1/ingredients/{salmon['id']}/parent", json={"parent_id": fish["id"]}
    )
    assert r.status_code == 200, r.text
    found = {i["name"]: i for i in await read(admin_client, INGREDIENTS)}
    assert found["salmon"]["parent_id"] == fish["id"]
    assert found["salmon"]["category_key"] == "seafood"
    assert found["salmon"]["staple"] is None
    assert all(i["spellings"] == sorted(i["spellings"]) for i in found.values())


async def test_what_many_recipes_use_is_assumed_to_be_at_home(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    for name, category in (("cumin", "spices"), ("onion", "produce"), ("nigella", "spices")):
        await make_ingredient(admin_client, name, category=category, perishability="shelf_stable")
    for n in range(6):
        extra = " and @nigella" if n < 4 else ""
        # Named twice in one recipe is still one recipe.
        recipes_repo.write(f"r{n}.cook", f"Fry @onion with @cumin{{1%tsp}}, @cumin{extra}.\n")
    recipes_repo.commit("one")
    await rescan(admin_client)
    found = {i["name"]: i["staple"] for i in await read(admin_client, INGREDIENTS)}
    assert found == {"cumin": "assumed", "onion": None, "nigella": None}


@pytest.mark.parametrize(
    ("uses", "recipes", "keeps", "category", "assumed"),
    [
        (25, 300, "shelf_stable", "pantry", True),
        (24, 300, "shelf_stable", "pantry", False),
        (5, 60, "shelf_months", "spices", True),
        (4, 10, "shelf_stable", "pantry", False),
        (90, 300, "refrigerated", "pantry", False),
        (90, 300, "shelf_months", "produce", False),
        (90, 300, "shelf_stable", None, True),
    ],
)
def test_the_staple_rule(uses: int, recipes: int, keeps: str, category: str | None, assumed: bool):
    row = Ingredient(id=uuid.uuid4(), name="x", perishability=keeps, category=category)
    assert assumed_staple(row, uses, recipes) is assumed


@pytest.mark.parametrize(
    ("meta", "said"),
    [
        ({}, (None, None)),
        ({"source": "Gran"}, ("Gran", None)),
        ({"source": "https://r.example/a(1)"}, (None, "https://r.example/a(1)")),
        ({"source": "Gran (https://r.example/a)."}, ("Gran", "https://r.example/a")),
        ({"source": "Gran (https://r.example/a_(1))"}, ("Gran", "https://r.example/a_(1)")),
        (
            {"source": {"name": "Gran", "url": "https://r.example/a"}},
            ("Gran", "https://r.example/a"),
        ),
        (
            {"source.author": "Wren", "source.url": "https://r.example/a"},
            ("Wren", "https://r.example/a"),
        ),
        ({"source": {"name": "Gran", "url": "javascript:alert(1)"}}, ("Gran", None)),
        ({"source": "Gran", "author": "Gran"}, ("Gran", None)),
        ({"source": ["a", "b"]}, ("a, b", None)),
    ],
)
def test_who_a_recipe_came_from(meta: dict[str, Any], said: tuple[str | None, str | None]):
    assert credit(meta) == said


# --- who may carry it (6E.7) ---------------------------------------------------------


async def test_a_phone_connected_by_code_carries_the_recipes(
    admin_client: httpx.AsyncClient,
):
    made = await admin_client.post(
        "/api/v1/capture/phones", json={"name": "phone", "address": "http://kitchen.local:8080"}
    )
    assert made.json()["token"]["scopes"] == ["kitchen:read", "receipts:capture"]


async def test_an_earlier_phone_is_allowed_and_stopped_with_the_token_it_has(
    admin_client: httpx.AsyncClient, client: httpx.AsyncClient
):
    made = (
        await admin_client.post(
            "/api/v1/api-tokens", json={"name": "phone", "scopes": ["receipts:capture"]}
        )
    ).json()
    path = f"/api/v1/api-tokens/{made['token']['id']}/recipes"
    held = {"Authorization": f"Bearer {made['plaintext']}"}
    async with httpx.AsyncClient(transport=client._transport, base_url="http://test") as phone:
        assert (await phone.get(RECIPES, headers=held)).status_code == 403
        # Never by the phone itself.
        assert (await phone.put(path, json={"allowed": True}, headers=held)).status_code == 403

        for _ in range(2):  # twice is harmless
            allowed = await admin_client.put(path, json={"allowed": True})
            assert allowed.status_code == 200, allowed.text
            assert allowed.json()["scopes"] == ["kitchen:read", "receipts:capture"]
        assert (await phone.get(RECIPES, headers=held)).status_code == 200
        assert (await phone.get("/api/v1/purchases", headers=held)).status_code == 403

        stopped = await admin_client.put(path, json={"allowed": False})
        assert stopped.json()["scopes"] == ["receipts:capture"]
        assert (await phone.get(RECIPES, headers=held)).status_code == 403
        assert (await phone.get("/api/v1/capture/stores", headers=held)).status_code == 200


async def test_only_ones_own_connected_phone_is_given_the_recipes(
    admin_client: httpx.AsyncClient, owner_conn: asyncpg.Connection
):
    async def make(scope: str) -> str:
        r = await admin_client.post("/api/v1/api-tokens", json={"name": "t", "scopes": [scope]})
        return f"/api/v1/api-tokens/{r.json()['token']['id']}"

    async def allow(path: str) -> tuple[int, str]:
        r = await admin_client.put(f"{path}/recipes", json={"allowed": True})
        return r.status_code, r.json()["error"]["code"]

    for scope in ("*", "vendors:read"):
        assert await allow(await make(scope)) == (409, "not_a_phone")
    revoked = await make("receipts:capture")
    await admin_client.post(f"{revoked}/revoke")
    assert await allow(revoked) == (409, "token_revoked")
    assert await allow(f"/api/v1/api-tokens/{uuid.uuid4()}") == (404, "not_found")
    other = await make("receipts:capture")
    someone = await owner_conn.fetchval(
        "INSERT INTO app_user (id, email, display_name, password_hash, role, active)"
        " VALUES (gen_random_uuid(), 'wren@example.com', 'Wren', 'x', 'member', true)"
        " RETURNING id"
    )
    await owner_conn.execute(
        "UPDATE api_token SET user_id = $1 WHERE id = $2", someone, uuid.UUID(other.split("/")[-1])
    )
    assert await allow(other) == (404, "not_found")
