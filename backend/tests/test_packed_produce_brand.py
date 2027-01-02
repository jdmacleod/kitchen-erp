"""Packed produce keeps its page's brand, loose produce doesn't (03, 1H; issue 694).

Stores, brands, pages and products are invented.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import asyncpg
import pytest

from app.catalog.proposals import Candidate
from app.services import new_products
from app.services.proposals import Evidence
from tests.catalog_helpers import make_ingredient, make_product, seed_units_via_service
from tests.pricebook_helpers import make_location
from tests.test_brand_families import SRC, bundle
from tests.test_brand_families import run as import_brands
from tests.test_catalog_cleanup import accept, by_kind, suggestions
from tests.test_proposals import capture, user

STORE, MAKER = "Pellar Grocer", "Lantern Farms"
PAGE = "https://www.pellar-grocer.example.test/p/lantern-potatoes-5510"
BAG = {"qty": "5", "unit": "lb"}
__all__ = ["user"]


@pytest.mark.parametrize(
    ("qty", "unit", "per_weight", "packed"),
    [
        ("5", "lb", False, True), ("12", "oz", False, True), ("500", "ml", False, True),
        ("6", "each", False, True), ("1", "dozen", False, True), ("1", "each", False, False),
        ("1", "bunch", False, False), ("2", "bunch", False, False), ("1", "lb", True, False),
        (None, None, False, False), ("0", "lb", False, False),
    ],
)  # fmt: skip
def test_what_is_packed(qty, unit, per_weight, packed):
    size = Decimal(qty) if qty else None
    assert new_products.is_packed(size, unit, per_weight=per_weight) is packed


@pytest.mark.parametrize(
    ("brand", "house", "packed", "typed", "why"),
    [
        (MAKER, False, True, False, None),
        (MAKER, False, False, False, "loose"),
        (MAKER, False, False, True, None),
        (STORE, True, True, False, None),
        (STORE, False, True, False, "store_name"),
        (STORE, True, False, True, "store_name"),
        ("Organic", False, True, False, "not_a_brand"),
        ("WET VEGETABLES - Roots", False, True, False, "not_a_brand"),
    ],
)
def test_why_a_brand_is_dropped(brand, house, packed, typed, why):
    found = new_products.why_dropped(
        brand, {"pellar grocer"}, house=house, packed=packed, typed=typed
    )
    assert found == why


def test_a_page_without_a_store_still_says_it_is_priced_per_weight():
    fields = {"price": {"value": {"amount": "0.69", "qty": "1", "unit": "lb"}, "source": "x"}}
    assert new_products.sold_by_weight(fields, None)
    assert not new_products.sold_by_weight(fields, {"amount": "2", "qty": "1", "unit": "each"})
    assert new_products.sold_by_weight({"average_weight": {"value": "0.4 lb"}}, None)
    assert not new_products.sold_by_weight({}, None)


@pytest.fixture
async def potato(admin_client, db_session) -> dict:
    await seed_units_via_service(db_session)
    return await make_ingredient(admin_client, "lantern potato", category="produce")


@pytest.fixture
async def store(admin_client) -> dict:
    return await make_location(admin_client, STORE, f"{STORE} Uptown")


async def _own_brand() -> None:
    family = {
        "key": "pellar", "name": "Pellar", "kind": "retailer", "sources": SRC,
        "brands": [{"key": "pellar/own", "name": STORE, "tier": "standard", "sources": SRC}],
    }  # fmt: skip
    await import_brands(bundle(family))


async def _clip(user, store, brand=STORE, pack=BAG, unit="each", url=PAGE):
    price = {"amount": "3.99", "qty": "1", "unit": unit}
    found = [
        Candidate("title", "Lantern potatoes", "page_data"),
        Candidate("brand", brand, "page_data"),
        Candidate("price", price, "page_data"),
    ]
    if pack:
        found.append(Candidate("pack", pack, "page_data"))
    listing = {"vendor_id": store["vendor"]["id"], "canonical_url": url, "title": "Potatoes"}
    evidence = Evidence(found, listing=listing, price={**price, "is_promo": False})
    return str((await capture(user, evidence, url=url)).proposal.id)


async def _check(client, proposal_id: str, ingredient: dict, **body) -> tuple:
    r = await client.post(
        f"/api/v1/product-proposals/{proposal_id}/brand-check",
        json={"ingredient_id": ingredient["id"], **body},
    )
    assert r.status_code == 200, r.text
    return r.json()["dropped"], r.json()["kind"]


async def _accept(client, proposal_id: str, ingredient: dict, **body) -> dict:
    r = await client.post(
        f"/api/v1/product-proposals/{proposal_id}/accept",
        json={"action": "new", "ingredient_id": ingredient["id"], **body},
    )
    assert r.status_code == 200, r.text
    return (await client.get(f"/api/v1/products/{r.json()['result']['product_id']}")).json()


async def test_a_stores_own_bag_is_its_store_brand(admin_client, user, store, potato):
    await _own_brand()
    bag = await _clip(user, store)
    assert await _check(admin_client, bag, potato) == (None, "private_label")
    p = await _accept(admin_client, bag, potato)
    assert (p["brand"], p["kind"]) == (STORE, "private_label")


@pytest.mark.parametrize(
    ("pack", "unit", "kind"),
    [
        (None, "each", "loose"),
        ({"qty": "1", "unit": "each"}, "each", "loose"),
        ({"qty": "1", "unit": "lb"}, "lb", "random_weight"),
    ],
)
async def test_the_same_stores_loose_produce_has_no_brand(
    admin_client, user, store, potato, pack, unit, kind
):
    await _own_brand()
    loose = await _clip(user, store, pack=pack, unit=unit)
    assert await _check(admin_client, loose, potato) == ("store_name", kind)
    p = await _accept(admin_client, loose, potato)
    assert (p["brand"], p["kind"]) == (None, kind)


async def test_a_stores_name_nobody_lists_as_a_brand_is_dropped(admin_client, user, store, potato):
    bag = await _clip(user, store)
    assert await _check(admin_client, bag, potato) == ("store_name", "loose")
    assert (await _accept(admin_client, bag, potato))["brand"] is None


async def test_a_packed_makers_brand_is_kept(admin_client, user, store, potato):
    frozen = await _clip(user, store, brand=MAKER, pack={"qty": "12", "unit": "oz"})
    p = await _accept(admin_client, frozen, potato)
    assert (p["brand"], p["kind"]) == (MAKER, "branded")


async def test_a_person_may_keep_a_brand_that_would_be_dropped(admin_client, user, store, potato):
    loose = await _clip(user, store, pack=None)
    p = await _accept(admin_client, loose, potato, keep_brand=True)
    assert p["brand"] == STORE


async def test_the_check_follows_the_persons_edits_and_ingredient(
    admin_client, user, store, potato
):
    loose = await _clip(user, store, brand=MAKER, pack=None)
    assert await _check(admin_client, loose, potato) == ("loose", "loose")
    assert (await _check(admin_client, loose, potato, edits={"pack": BAG}))[0] is None
    assert (await _check(admin_client, loose, potato, edits={"brand": "Tall Grass"}))[0] is None
    per_lb = {"amount": "1", "qty": "1", "unit": "lb"}
    edited = await _check(admin_client, loose, potato, edits={"pack": BAG}, price=per_lb)
    assert edited == ("loose", "random_weight")
    url = f"/api/v1/product-proposals/{loose}/brand-check"
    new = {"ingredient_name": "lantern oats", "ingredient_category": "pantry"}
    assert (await admin_client.post(url, json=new)).json()["dropped"] is None
    new = {"ingredient_name": "lantern beet", "ingredient_category": "produce"}
    assert (await admin_client.post(url, json=new)).json()["dropped"] == "loose"
    gone = await admin_client.post(url, json={"ingredient_id": str(uuid.uuid4())})
    assert gone.status_code == 404


async def _forget_brand(conn: asyncpg.Connection, product: dict) -> None:
    """As it was saved before packed produce kept its brand."""
    await conn.execute(
        "UPDATE product SET brand = NULL, brand_id = NULL, kind = 'loose' WHERE id = $1",
        uuid.UUID(product["id"]),
    )


async def test_cleanup_offers_a_packed_products_brand_back(
    admin_client, user, store, potato, owner_conn
):
    await _own_brand()
    bag = await _accept(admin_client, await _clip(user, store), potato)
    tin_page = await _clip(
        user, store, brand=MAKER, pack={"qty": "9", "unit": "oz"}, url=f"{PAGE}-9"
    )
    tin = await _accept(admin_client, tin_page, potato)
    loose = await _accept(
        admin_client, await _clip(user, store, pack=None, url=f"{PAGE}-0"), potato
    )
    for p in (bag, tin):
        await _forget_brand(owner_conn, p)
    found = by_kind(await suggestions(admin_client), "product_page_brand")
    assert {(s["subject_id"], s["after"], s["confidence"]) for s in found} == {
        (bag["id"], f"brand “{STORE}”, a store brand", "sure"),
        (tin["id"], f"brand “{MAKER}”", "guess"),
    }
    assert loose["id"] not in {s["subject_id"] for s in found}
    key = next(s["key"] for s in found if s["subject_id"] == bag["id"])
    await accept(admin_client, key)
    p = (await admin_client.get(f"/api/v1/products/{bag['id']}")).json()
    assert (p["brand"], p["kind"]) == (STORE, "private_label")
    left = await suggestions(admin_client)
    # Nothing now asks to take the brand off again.
    assert bag["id"] not in {s["subject_id"] for s in left if "brand" in s["kind"]}


async def test_cleanup_leaves_a_brand_the_person_changed(
    admin_client, user, store, potato, owner_conn
):
    edited = await _clip(user, store, brand=MAKER)
    product = await _accept(admin_client, edited, potato, edits={"brand": "Tall Grass"})
    await _forget_brand(owner_conn, product)
    assert by_kind(await suggestions(admin_client), "product_page_brand") == []


async def test_cleanup_gives_packed_produce_a_kind_instead_of_taking_its_brand(
    admin_client, potato, owner_conn
):
    made = {"brand": MAKER, "pack_qty": "5", "pack_unit": "lb"}
    packed = await make_product(admin_client, potato["id"], "Lantern potatoes", **made)
    bare = await make_product(admin_client, potato["id"], "Lantern spuds", brand=MAKER)
    await owner_conn.execute("UPDATE product SET kind = 'loose'")
    found = by_kind(await suggestions(admin_client), "product_brand")
    assert {s["subject_id"]: s["after"] for s in found} == {
        packed["id"]: "branded",
        bare["id"]: "no brand, sold loose",
    }
