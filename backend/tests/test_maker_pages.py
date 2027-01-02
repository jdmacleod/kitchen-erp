"""A product's page on its maker's own site (04, 2M; #683). Invented makers and pages."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import MakerSite, PriceObservation, Product, ProductImage
from app.services import maker_pages
from tests import geo_helpers as gh
from tests import test_page_captures as captures
from tests.test_clip_for_lines import OATS, _groups, _setup
from tests.test_clip_photos_helper import jpeg
from tests.test_page_captures import page

no_network = gh.no_network
media_root = captures.media_root
API = "/api/v1"
MAKER = "Larkspur Foods"
URL = "https://larkspur.example.test/shop/stone-cut-oats"


def maker_page(**over) -> dict:
    """A maker's shop page: structured data with a size and a price, and no store."""
    product = {
        "@type": "Product",
        "name": "Stone-cut Oats",
        "offers": {"@type": "Offer", "price": "6.25", "priceCurrency": "USD"},
        **over.pop("product", {}),
    }
    return page(
        page_url=over.pop("page_url", URL),
        canonical_url=None,
        title="Stone-cut Oats 500 g",
        meta={"og:title": "Stone-cut Oats 500 g"},
        structured_data=[json.dumps(product)],
        dom_text="",
        **over,
    )


async def _clip(client, **over):
    return await client.post(f"{API}/product-captures", json=maker_page(**over))


async def _accept(client, proposal: dict, **body) -> dict:
    if "action" not in body:
        r = await client.post(f"{API}/ingredients", json={"name": "Oats", "category": "pantry"})
        body = {"action": "new", "ingredient_id": r.json()["id"]}
    r = await client.post(f"{API}/product-proposals/{proposal['id']}/accept", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _address(client, url: str = URL) -> dict:
    r = await client.post(f"{API}/product-captures/address", json={"page_url": url})
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_makers_page_gives_its_details_and_no_price(admin_client, db_session, no_network):
    brand = {"brand": {"@type": "Brand", "name": "Larkspur"}}
    r = await _clip(admin_client, maker=MAKER, product=brand)
    assert r.status_code == 201, r.text
    proposal = r.json()
    assert (proposal["vendor"], proposal["price"]) == (None, None)
    assert proposal["maker"] == {
        "name": MAKER, "url": URL, "price": {"amount": "6.25", "qty": "1", "unit": "each"},
        "bought_at": None,
    }  # fmt: skip
    assert proposal["fields"]["brand"]["value"] == "Larkspur"
    assert proposal["fields"]["brand"]["source"] == "manufacturer"
    title = proposal["fields"]["title"]
    assert (title["source"], title["via"]) == ("page_data", "maker")

    product_id = (await _accept(admin_client, proposal))["product_id"]
    pages = (await admin_client.get(f"{API}/products/{product_id}/maker-pages")).json()["items"]
    assert [(p["name"], p["url"], Decimal(p["price"]["amount"])) for p in pages] == [
        (MAKER, URL, Decimal("6.25"))
    ]
    assert await db_session.scalar(select(func.count()).select_from(PriceObservation)) == 0
    await db_session.rollback()


async def test_recording_a_price_from_a_makers_page_is_impossible(
    admin_client, db_session, no_network
):
    proposal = (await _clip(admin_client, maker=MAKER)).json()
    oats = await admin_client.post(
        f"{API}/ingredients", json={"name": "Oats", "category": "pantry"}
    )
    r = await admin_client.post(
        f"{API}/product-proposals/{proposal['id']}/accept",
        json={
            "action": "new", "ingredient_id": oats.json()["id"], "record_price": True,
            "price": {"amount": "6.25", "qty": "1", "unit": "each"},
        },
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert await db_session.scalar(select(func.count()).select_from(PriceObservation)) == 0
    await db_session.rollback()


async def test_the_maker_is_the_brand_when_the_page_names_none(admin_client, no_network):
    fields = (await _clip(admin_client, maker=MAKER)).json()["fields"]
    assert (fields["brand"]["value"], fields["brand"]["source"]) == (MAKER, "manufacturer")


async def test_the_site_is_remembered_and_can_be_changed(admin_client, db_session, no_network):
    assert (await _address(admin_client))["maker"] is None
    await _clip(admin_client, maker=MAKER)
    other = "https://www.larkspur.example.test/shop/rye-flakes"
    assert (await _address(admin_client, other))["maker"] == MAKER
    again = await _clip(admin_client, page_url=other)
    assert again.json()["maker"]["name"] == MAKER

    await _clip(admin_client, page_url=other, maker="Larkspur Mill")
    assert (await _address(admin_client))["maker"] == "Larkspur Mill"
    plain = await _clip(admin_client, page_url=other, without_store=True)
    assert plain.json()["maker"] is None
    assert (await _address(admin_client))["maker"] is None
    assert (await db_session.scalars(select(MakerSite))).all() == []
    await db_session.rollback()


async def test_two_first_answers_for_a_site_leave_one(admin_client, db_session, no_network):
    """The second saves over the first, which it may not have seen when it began."""
    for name in (MAKER, "Larkspur Mill"):
        await maker_pages.settle_site(db_session, URL, maker=name, not_maker=False)
    assert (await db_session.scalars(select(MakerSite.name))).all() == ["Larkspur Mill"]
    await db_session.rollback()


@pytest.mark.parametrize("gtin", [None, "0036000291452"])
async def test_clipping_the_page_again_updates_the_one_product(
    admin_client, db_session, no_network, gtin
):
    product = {"gtin13": gtin} if gtin else {}
    first = (await _clip(admin_client, maker=MAKER, product=product)).json()
    product_id = (await _accept(admin_client, first))["product_id"]

    assert (await _address(admin_client))["known"]["product_id"] == product_id
    offers = {"offers": {"@type": "Offer", "price": "7.10", "priceCurrency": "USD"}}
    second = (await _clip(admin_client, product={**product, **offers})).json()
    assert second["match"]["strong"]["product_id"] == product_id
    await _accept(admin_client, second, action="update", product_id=product_id)
    assert await db_session.scalar(select(func.count()).select_from(Product)) == 1
    await db_session.rollback()
    pages = (await admin_client.get(f"{API}/products/{product_id}/maker-pages")).json()["items"]
    assert [Decimal(p["price"]["amount"]) for p in pages] == [Decimal("7.10")]


async def test_a_newer_clip_replaces_the_one_still_waiting(admin_client, no_network):
    first = (await _clip(admin_client, maker=MAKER)).json()
    offers = {"offers": {"@type": "Offer", "price": "7.10", "priceCurrency": "USD"}}
    second = (await _clip(admin_client, maker=MAKER, product=offers)).json()
    old = (await admin_client.get(f"{API}/product-proposals/{first['id']}")).json()
    assert (old["status"], second["status"]) == ("superseded", "pending")


async def test_a_makers_photos_are_the_manufacturers(
    admin_client, db_session, media_root, no_network
):
    await _clip(
        admin_client, maker=MAKER, images=[{"url": f"{URL}/oats.jpg", "data_base64": jpeg()}]
    )
    row = (await db_session.scalars(select(ProductImage))).one()
    assert (row.source_kind, row.vendor_id) == ("manufacturer", None)
    await db_session.rollback()


async def test_a_page_has_one_owner(admin_client, admin, db_session, no_network):
    store, _ = await _setup(admin_client, admin, db_session)
    vendor_id = store["vendor"]["id"]
    for body in ({"vendor_id": vendor_id}, {"without_store": True}):
        assert (await _clip(admin_client, maker=MAKER, **body)).status_code == 422
    assert (await _clip(admin_client, maker="  ")).status_code == 422
    # A store's own page stays the store's.
    r = await admin_client.post(f"{API}/product-captures", json=page(maker=MAKER))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "vendor_page")


async def test_a_makers_page_clipped_for_a_receipt_line_matches_it_at_the_store(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    for_lines = {"vendor_id": store["vendor"]["id"], "raw_text_norm": OATS}
    proposal = (await _clip(admin_client, maker=MAKER, for_lines=for_lines)).json()
    done = await _accept(admin_client, proposal)
    assert done["result"]["identified_lines"] == 2
    assert ("Juniper Market", OATS) not in await _groups(admin_client)


async def test_a_merge_moves_the_makers_page(admin_client, no_network):
    lost = (await _accept(admin_client, (await _clip(admin_client, maker=MAKER)).json()))[
        "product_id"
    ]
    loser = (await admin_client.get(f"{API}/products/{lost}")).json()
    kept = await admin_client.post(f"{API}/products", json={
        "ingredient_id": loser["ingredient"]["id"], "name": "Oats, stone-cut", "kind": "loose",
        "allow_duplicate": True,
    })  # fmt: skip
    assert kept.status_code == 201, kept.text
    kept_id = kept.json()["id"]
    r = await admin_client.post(f"{API}/products/{lost}/merge", json={"survivor_id": kept_id})
    assert r.status_code == 200, r.text
    pages = (await admin_client.get(f"{API}/products/{kept_id}/maker-pages")).json()["items"]
    assert [p["url"] for p in pages] == [URL]


async def _store(client, name: str) -> str:
    r = await client.post(f"{API}/vendors", json={"name": name, "kind": "independent"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _bought_at(client, product_id: str) -> dict | None:
    pages = (await client.get(f"{API}/products/{product_id}/maker-pages")).json()["items"]
    return pages[0]["bought_at"]


async def test_the_store_it_is_bought_at_is_kept_without_a_price(
    admin_client, db_session, no_network
):
    store = await _store(admin_client, "Juniper Market")
    oats = await admin_client.post(
        f"{API}/ingredients", json={"name": "Oats", "category": "pantry"}
    )
    new = {"action": "new", "ingredient_id": oats.json()["id"]}
    first = (await _clip(admin_client, maker=MAKER)).json()
    accept = f"{API}/product-proposals/{first['id']}/accept"
    r = await admin_client.post(accept, json={**new, "bought_at_vendor_id": str(uuid.uuid4())})
    assert r.status_code == 404
    done = await _accept(admin_client, first, **new, bought_at_vendor_id=store)
    product_id = done["product_id"]
    named = {"id": store, "name": "Juniper Market"}
    assert await _bought_at(admin_client, product_id) == named
    assert await db_session.scalar(select(func.count()).select_from(PriceObservation)) == 0
    await db_session.rollback()

    # The next clip offers it again, and the person may take it off.
    again = (await _clip(admin_client, product={"description": "In stock"})).json()
    assert again["maker"]["bought_at"] == named
    update = {"action": "update", "product_id": product_id}
    await _accept(admin_client, again, **update)
    assert await _bought_at(admin_client, product_id) == named  # nothing was said
    third = (await _clip(admin_client, product={"description": "Sold out"})).json()
    await _accept(admin_client, third, **update, bought_at_vendor_id=None)
    assert await _bought_at(admin_client, product_id) is None


async def test_a_receipt_lines_store_is_offered_as_where_it_is_bought(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    for_lines = {"vendor_id": store["vendor"]["id"], "raw_text_norm": OATS}
    proposal = (await _clip(admin_client, maker=MAKER, for_lines=for_lines)).json()
    assert proposal["maker"]["bought_at"]["name"] == "Juniper Market"


async def test_details_can_be_added_to_a_similar_product(admin_client, no_network):
    oats = await admin_client.post(
        f"{API}/ingredients", json={"name": "Oats", "category": "pantry"}
    )
    mine = await admin_client.post(f"{API}/products", json={
        "ingredient_id": oats.json()["id"], "name": "Stone-cut oats", "kind": "loose",
    })  # fmt: skip
    product_id = mine.json()["id"]
    gtin = {"gtin13": "0036000291452"}
    proposal = (await _clip(admin_client, maker=MAKER, product=gtin)).json()
    assert product_id in [c["product_id"] for c in proposal["candidates"]]
    await _accept(admin_client, proposal, action="update", product_id=product_id)
    product = (await admin_client.get(f"{API}/products/{product_id}")).json()
    assert (product["name"], product["brand"]) == ("Stone-cut oats", MAKER)
    assert product["barcode"] is not None
