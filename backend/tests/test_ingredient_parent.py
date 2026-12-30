"""A kind of an ingredient prices its parent's lines (07, 3D; #525).

Stores, products and recipes are invented. Bottles are 1 l, so $20.00 is $0.02 a ml
and a 60 ml pour of it is $1.2000.
"""

from __future__ import annotations

import uuid

import httpx
import pytest

from app.catalog import standard
from app.services import catalog, ingredient_made_by, ingredient_parent
from app.services.recipe_cost_triggers import RecomputeResult
from tests.catalog_helpers import make_ingredient, make_product
from tests.conftest import run_alembic
from tests.pricebook_helpers import shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_catalog_cleanup import by_kind, suggestions
from tests.test_cleanup_moves import accept, moves, spirits
from tests.test_posted_prices import post_listing_price
from tests.test_products_helper import helper  # noqa: F401  the stub helper's client
from tests.test_recipe_cost_offers import _in_the_ad_week, circular, harbor  # noqa: F401
from tests.test_recipe_costing import cost, days_ago, indexed, lines_by_name, market

DRAM = "Pour @whiskey{60%ml} over @bourbon{30%ml}.\n"


async def bottle(client, ingredient: dict, name: str) -> dict:
    return await make_product(client, ingredient["id"], name, pack_qty="1", pack_unit="l")


async def link(client, kind: dict, parent: dict) -> httpx.Response:
    return await client.put(
        f"/api/v1/ingredients/{kind['id']}/parent", json={"parent_id": parent["id"]}
    )


async def read(client, ingredient: dict) -> dict:
    return (await client.get(f"/api/v1/ingredients/{ingredient['id']}")).json()


@pytest.fixture
async def bar(admin_client, db_session, recipes_repo: TempRepo) -> dict:  # noqa: F811
    found = await spirits(admin_client, db_session, "whiskey", "bourbon", "rye-whiskey")
    loc = await market(admin_client)
    bourbon = await bottle(admin_client, found["bourbon"], "Harbor Bourbon")
    await shelf(admin_client, bourbon["id"], loc["id"], "20.00", observed_at=days_ago(5))
    recipe = await indexed(admin_client, recipes_repo, "dram.cook", DRAM)
    return found | {"loc": loc, "bottle": bourbon, "recipe": recipe}


async def lines(client, bar: dict, **params) -> dict[str, dict]:
    return lines_by_name(await cost(client, bar["recipe"]["id"], **params))


# --- which price ------------------------------------------------------------------------


async def test_a_kind_prices_its_parents_line_and_never_the_other_way(admin_client, bar):
    assert (await lines(admin_client, bar))["whiskey"]["status"] == "unpriced"
    r = await link(admin_client, bar["bourbon"], bar["whiskey"])
    assert r.status_code == 200, r.text
    assert r.json()["parent"] == {"id": bar["whiskey"]["id"], "name": "whiskey"}
    assert r.json()["recomputed"] == 1
    assert (await read(admin_client, bar["whiskey"]))["kinds"] == [
        {"id": bar["bourbon"]["id"], "name": "bourbon"}
    ]
    got = await lines(admin_client, bar)
    whiskey, bourbon = got["whiskey"], got["bourbon"]
    assert (whiskey["status"], whiskey["consumed_cost"]) == ("priced", "1.2000")
    assert (whiskey["kind_used"], whiskey["alternative"]) == ("bourbon", None)
    assert whiskey["line"]["ingredient_name"] == "whiskey"
    assert (bourbon["consumed_cost"], bourbon["kind_used"]) == ("0.6000", None)

    # A whiskey of its own never prices the bourbon line.
    r = await admin_client.delete(f"/api/v1/ingredients/{bar['bourbon']['id']}/parent")
    assert r.status_code == 200 and r.json()["parent"] is None and r.json()["recomputed"] == 1
    assert (await lines(admin_client, bar))["whiskey"]["status"] == "unpriced"


async def test_its_own_price_wins_over_a_cheaper_or_newer_kind(admin_client, bar):
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    plain = await bottle(admin_client, bar["whiskey"], "Harbor Whiskey")
    # A posted price of its own doesn't beat a kind's shelf price.
    await post_listing_price(bar["loc"], plain, "50.00")
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    assert (await lines(admin_client, bar))["whiskey"]["kind_used"] == "bourbon"
    await shelf(admin_client, plain["id"], bar["loc"]["id"], "40.00", observed_at=days_ago(60))
    for params in ({}, {"basis": "cheapest"}, {"basis": "average", "window_days": 30}):
        line = (await lines(admin_client, bar, **params))["whiskey"]
        assert (line["consumed_cost"], line["kind_used"]) == ("2.4000", None), params


async def test_the_basis_picks_among_the_kinds_and_a_new_price_reaches_the_parent(
    admin_client, bar
):
    rye = await bottle(admin_client, bar["rye-whiskey"], "Harbor Rye")
    for kind in ("bourbon", "rye-whiskey"):
        assert (await link(admin_client, bar[kind], bar["whiskey"])).status_code == 200
    await shelf(admin_client, rye["id"], bar["loc"]["id"], "30.00", observed_at=days_ago(1))
    latest = (await lines(admin_client, bar))["whiskey"]
    assert (latest["consumed_cost"], latest["kind_used"]) == ("1.8000", "rye whiskey")
    cheapest = (await lines(admin_client, bar, basis="cheapest"))["whiskey"]
    assert (cheapest["consumed_cost"], cheapest["kind_used"]) == ("1.2000", "bourbon")


async def test_a_kinds_pack_is_measured_by_the_kinds_own_density(
    admin_client,
    recipes_repo: TempRepo,  # noqa: F811
):
    """A 500 ml jar at 0.9 g a ml holds 450 g; the general ingredient's 1.4 would say 700."""
    general = await make_ingredient(
        admin_client,
        "Moonsyrup",
        canonical_unit="g",
        density_g_per_ml="1.4",
        density_source="manual",
    )
    kind = await make_ingredient(
        admin_client,
        "Dark moonsyrup",
        canonical_unit="g",
        density_g_per_ml="0.9",
        density_source="manual",
    )
    jar = await make_product(admin_client, kind["id"], "Harbor jar", pack_qty="500", pack_unit="ml")
    loc = await market(admin_client)
    await shelf(admin_client, jar["id"], loc["id"], "9.00")
    assert (await link(admin_client, kind, general)).status_code == 200
    recipe = await indexed(admin_client, recipes_repo, "syrup.cook", "Stir @moonsyrup{100%g}.\n")
    [line] = (await cost(admin_client, recipe["id"]))["lines"]
    assert (line["consumed_cost"], line["basket_cost"], line["packs"]) == ("2.0000", "9.0000", "1")


async def test_a_line_can_be_pinned_to_a_kinds_product(admin_client, bar):
    path = f"/api/v1/recipes/{bar['recipe']['id']}/pins/whiskey"
    body = {"product_id": bar["bottle"]["id"]}
    r = await admin_client.put(path, json=body)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "product_does_not_fulfil")
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    plain = await bottle(admin_client, bar["whiskey"], "Harbor Whiskey")
    await shelf(admin_client, plain["id"], bar["loc"]["id"], "40.00")
    r = await admin_client.put(path, json=body)
    assert r.status_code == 200, r.text
    line = (await lines(admin_client, bar))["whiskey"]
    assert (line["pinned"], line["consumed_cost"]) == (True, "1.2000")

    async def offered(**params) -> set[str]:
        r = await admin_client.get(
            "/api/v1/products", params={"ingredient_id": bar["whiskey"]["id"], **params}
        )
        return {p["name"] for p in r.json()["items"]}

    assert await offered() == {"Harbor Whiskey"}
    for q in ({}, {"q": "harbor"}):
        assert await offered(include_kinds=True, **q) == {"Harbor Whiskey", "Harbor Bourbon"}


async def test_a_kinds_offer_waits_behind_a_price_of_the_lines_own(
    admin_client,
    helper,  # noqa: F811
    owner_conn,
    harbor,  # noqa: F811
    recipes_repo: TempRepo,  # noqa: F811
):
    """This week's offer is on barley; the line says groats, which barley is a kind of."""
    await circular(helper, owner_conn, harbor, size_qty="1", size_unit="kg")
    groats = await make_ingredient(admin_client, "Groats", canonical_unit="g")
    recipe = await indexed(admin_client, recipes_repo, "groats.cook", "Boil @groats{200%g}.\n")

    async def line() -> dict:
        kitchen = harbor["kitchen"]["id"]
        body = await cost(admin_client, recipe["id"], basis="offers", home_base_id=kitchen)
        return body["lines"][0]

    assert (await line())["status"] == "unpriced"
    assert (await link(admin_client, harbor["barley"]["ingredient"], groats)).status_code == 200
    got = await line()
    assert (got["consumed_cost"], got["kind_used"]) == (
        "0.4000",
        harbor["barley"]["ingredient"]["name"],
    )
    assert got["price"]["flyer_offer_id"] is not None
    own = await make_product(
        admin_client, groats["id"], "Harbor Groats", pack_qty="1", pack_unit="kg"
    )
    await shelf(admin_client, own["id"], harbor["market"]["id"], "9.00")
    got = await line()
    assert (got["consumed_cost"], got["kind_used"]) == ("1.8000", None)


# --- the link ---------------------------------------------------------------------------


async def test_only_one_level_one_unit_and_never_itself(admin_client, bar):
    async def refused(kind: str, parent: dict) -> tuple[int, str]:
        r = await link(admin_client, bar[kind], parent)
        return r.status_code, r.json()["error"]["code"]

    assert await refused("whiskey", bar["whiskey"]) == (422, "parent_itself")
    solid = await make_ingredient(admin_client, "Moonstone whiskey fudge", canonical_unit="g")
    assert await refused("bourbon", solid) == (422, "parent_unit")
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    assert await refused("rye-whiskey", bar["bourbon"]) == (409, "parent_is_kind")
    assert await refused("whiskey", bar["rye-whiskey"]) == (409, "has_kinds")


async def test_moving_a_kind_to_another_parent_recomputes_the_one_it_left(admin_client, bar):
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    other = await make_ingredient(admin_client, "Harbor spirit", canonical_unit="ml")
    assert (await link(admin_client, bar["bourbon"], other)).status_code == 200
    assert (await lines(admin_client, bar))["whiskey"]["status"] == "unpriced"


async def test_clearing_names_the_parent_it_has_now_not_the_one_first_read(
    admin_client, bar, db_session
):
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    read_first = await catalog.get_ingredient(db_session, uuid.UUID(bar["bourbon"]["id"]))
    await db_session.commit()
    other = await make_ingredient(admin_client, "Harbor spirit", canonical_unit="ml")
    assert (await link(admin_client, bar["bourbon"], other)).status_code == 200
    before = await ingredient_parent.clear_parent(db_session, read_first)
    assert str(before) == other["id"]


async def merge(client, survivor: dict, loser: dict) -> None:
    r = await client.post(
        "/api/v1/ingredients/merge",
        json={
            "survivor_id": survivor["id"],
            "loser_id": loser["id"],
            "name": survivor["name"],
            "copy_measures": [],
        },
    )
    assert r.status_code == 200, r.text


async def test_a_merge_keeps_the_kinds(admin_client, bar):
    old = await make_ingredient(admin_client, "Harbor whisky", canonical_unit="ml")
    assert (await link(admin_client, bar["bourbon"], old)).status_code == 200
    await merge(admin_client, bar["whiskey"], old)
    assert (await read(admin_client, bar["bourbon"]))["parent"]["name"] == "whiskey"
    assert (await lines(admin_client, bar))["whiskey"]["kind_used"] == "bourbon"


async def test_a_kind_merged_into_an_unlinked_ingredient_passes_on_its_parent(admin_client, bar):
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    kept = await make_ingredient(admin_client, "Harbor corn spirit", canonical_unit="ml")
    await merge(admin_client, kept, bar["bourbon"])
    assert (await read(admin_client, kept))["parent"]["name"] == "whiskey"
    assert (await lines(admin_client, bar))["whiskey"]["status"] == "priced"


async def test_a_kind_merged_into_its_parent_leaves_no_link(admin_client, bar):
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    await merge(admin_client, bar["whiskey"], bar["bourbon"])
    whiskey = await read(admin_client, bar["whiskey"])
    assert (whiskey["parent"], whiskey["kinds"]) == (None, [])
    line = (await lines(admin_client, bar))["whiskey"]
    assert (line["status"], line["kind_used"]) == ("priced", None)


# --- Tidy the catalog -------------------------------------------------------------------


async def test_tidy_offers_the_pairs_the_standard_list_names_one_at_a_time(admin_client, bar):
    offered = by_kind(await suggestions(admin_client), "ingredient_parent")
    assert {(s["subject"], s["after"], s["confidence"]) for s in offered} == {
        ("bourbon", "a kind of whiskey", "guess"),
        ("rye whiskey", "a kind of whiskey", "guess"),
    }
    [bourbon] = [s for s in offered if s["subject"] == "bourbon"]
    r = await accept(admin_client, bourbon)
    assert r.status_code == 200 and r.json()["applied"] == 1, r.text
    [result] = r.json()["results"]
    assert (result["recipes_recomputed"], result["recipes_failed"]) == (1, 0)
    assert (await lines(admin_client, bar))["whiskey"]["kind_used"] == "bourbon"
    left = by_kind(await suggestions(admin_client), "ingredient_parent")
    assert [s["subject"] for s in left] == ["rye whiskey"]


async def test_tidy_reports_the_recipes_a_link_could_not_cost_again(admin_client, bar, monkeypatch):
    async def fails(*args, **kwargs):
        return RecomputeResult(recipes_ok=2, recipes_failed=1)

    offered = by_kind(await suggestions(admin_client), "ingredient_parent")
    monkeypatch.setattr(
        ingredient_made_by.recipe_cost_triggers, "after_ingredient_bridge_changed", fails
    )
    r = await accept(admin_client, offered[0])
    [result] = r.json()["results"]
    assert (result["recipes_recomputed"], result["recipes_failed"]) == (2, 1)


async def test_a_move_to_a_kind_costs_no_line_its_price(admin_client, bar):
    filed = await bottle(admin_client, bar["whiskey"], "Larkspur Bourbon Whiskey")
    await shelf(admin_client, filed["id"], bar["loc"]["id"], "10.00")
    [s] = await moves(admin_client)
    assert len(s["consequences"]) == 1 and "make bourbon a kind of whiskey" in s["reason"]
    assert (await link(admin_client, bar["bourbon"], bar["whiskey"])).status_code == 200
    [s] = await moves(admin_client)
    assert s["consequences"] == []


def test_the_list_refuses_a_parent_that_is_missing_a_kind_or_in_another_unit():
    by = standard.by_key()
    for key, parent, said in (
        ("bourbon", "nothing-here", "is not an entry"),
        ("bourbon", "rye-whiskey", "is a kind of another entry"),
        ("bourbon", "bourbon", "is a kind of another entry"),
        ("bourbon", "egg", "is measured in each"),
    ):
        entries = {**by, key: by[key].model_copy(update={"parent": parent})}
        with pytest.raises(standard.StandardListError, match=said):
            standard.validate(tuple(entries.values()))


async def test_migration_0073_round_trips(owner_conn):
    column = (
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_name = 'ingredient' AND column_name = 'parent_id'"
    )
    try:
        run_alembic("downgrade", "0072")
        assert await owner_conn.fetchval(column) == 0
    finally:
        run_alembic("upgrade", "head")
    assert await owner_conn.fetchval(column) == 1
