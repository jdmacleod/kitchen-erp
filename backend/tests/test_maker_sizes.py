"""A maker's page that lists several sizes, and bundles (04, 2M; #683). Invented pages."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from app.catalog import sizes
from tests import geo_helpers as gh
from tests import test_page_captures as captures
from tests.test_maker_pages import API, MAKER, URL, _accept
from tests.test_page_captures import page
from tests.test_products_helper import answer, ask, helper, post_answer

no_network = gh.no_network
media_root = captures.media_root
__all__ = ["helper", "media_root", "no_network"]
SMALL, LARGE = "0036000291452", "4006381333931"


def variant(name: str, number: str, price: str, **over) -> dict:
    return {
        "@type": "Product", "name": f"Stone-cut Oats - {name}", "sku": number,
        "offers": {"@type": "Offer", "price": price, "url": f"{URL}?variant={number}"}, **over,
    }  # fmt: skip


SIZES = [
    variant("12 oz", "11", "6.25", gtin12="036000291452"),
    variant("24 oz", "22", "11.00", gtin13=LARGE),
    variant("Bundle of 2", "33", "12.00"),
]


def group(*variants: dict, **over) -> dict:
    data = {"@type": "ProductGroup", "name": "Stone-cut Oats", "hasVariant": list(variants)}
    return {**data, **over}


async def _clip(client, *blocks: dict, url: str = URL, **over) -> dict:
    body = page(
        page_url=url, canonical_url=None, title="Stone-cut Oats", dom_text="",
        meta={"og:title": "Stone-cut Oats 12 oz", "itemprop:gtin12": "036000291452"},
        structured_data=[json.dumps(b) for b in blocks or [group(*SIZES)]],
        **{"maker": MAKER, **over},
    )  # fmt: skip
    r = await client.post(f"{API}/product-captures", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _choose(client, proposal: dict, size: str, count: int | None = None):
    return await client.put(
        f"{API}/product-proposals/{proposal['id']}/size", json={"size": size, "count": count}
    )


def _values(proposal: dict) -> dict:
    names = ("title", "pack", "pieces", "gtin", "item_number")
    return {n: f["value"] for n, f in proposal["fields"].items() if n in names}


async def test_review_asks_which_size_and_mixes_nothing(admin_client, no_network):
    proposal = await _clip(admin_client)
    assert _values(proposal) == {"title": "Stone-cut Oats"}
    assert proposal["maker"]["price"] is None
    listed = [(s["key"], s["pack"] and s["pack"]["qty"], s["bundle"]) for s in proposal["sizes"]]
    assert listed == [(f"0{SMALL}", "12", False), (f"0{LARGE}", "24", False), ("33", None, True)]
    oats = await admin_client.post(f"{API}/ingredients", json={"name": "Oats", "category": "x"})
    accept = f"{API}/product-proposals/{proposal['id']}/accept"
    r = await admin_client.post(
        accept, json={"action": "new", "ingredient_id": oats.json()["id"], "kind": "branded"}
    )
    assert (r.status_code, r.json()["error"]["code"]) == (409, "size_not_chosen")

    large = (await _choose(admin_client, proposal, f"0{LARGE}")).json()
    assert large["chosen_size"] == f"0{LARGE}"
    wanted = {"pack": {"qty": "24", "unit": "oz"}, "gtin": f"0{LARGE}", "item_number": "22"}
    assert _values(large) == {"title": "Stone-cut Oats", **wanted}
    assert large["fields"]["pack"]["source"] == "manufacturer"
    assert large["fields"]["pack"]["alternatives"] == []
    assert large["fields"]["pack"]["conflict"] is False
    assert Decimal(large["maker"]["price"]["amount"]) == Decimal("11.00")

    # A second thought leaves nothing of the first.
    small = (await _choose(admin_client, proposal, f"0{SMALL}")).json()
    assert _values(small)["gtin"] == f"0{SMALL}"
    assert small["fields"]["gtin"]["alternatives"] == []
    other = (await _choose(admin_client, proposal, "other")).json()
    assert (_values(other), other["chosen_size"]) == ({"title": "Stone-cut Oats"}, "other")


async def test_the_size_in_the_address_is_first_and_chosen(admin_client, no_network):
    proposal = await _clip(admin_client, url=f"{URL}?variant=22&ref=mail")
    assert [s["on_page"] for s in proposal["sizes"]] == [True, False, False]
    assert proposal["chosen_size"] == proposal["sizes"][0]["key"] == f"0{LARGE}"
    assert _values(proposal)["pack"] == {"qty": "24", "unit": "oz"}


async def test_a_bundle_asks_how_many_and_is_never_one(admin_client, no_network):
    proposal = await _clip(admin_client, url=f"{URL}?variant=33")
    assert (proposal["sizes"][0]["key"], proposal["sizes"][0]["count"]) == ("33", 2)
    assert proposal["chosen_size"] is None  # it asks, even when the address names it
    r = await _choose(admin_client, proposal, "33")
    assert (r.status_code, r.json()["error"]["code"]) == (422, "count_needed")
    chosen = (await _choose(admin_client, proposal, "33", 2)).json()
    # Two sizes are sold, so what each holds can't be told.
    assert _values(chosen)["pack"] == {"qty": "2", "unit": "each"}
    product = (await _accept(admin_client, chosen))["product_id"]
    saved = (await admin_client.get(f"{API}/products/{product}")).json()
    assert (Decimal(saved["pack_qty"]), saved["pack_unit"]) == (2, "each")


async def test_a_bundle_of_the_one_size_sold_adds_up(admin_client, no_network):
    jars = variant("2 jars", "44", "12.00")
    proposal = await _clip(admin_client, group(SIZES[0], jars))
    chosen = (await _choose(admin_client, proposal, "44", 2)).json()
    assert _values(chosen)["pack"] == {"qty": "24", "unit": "oz"}
    assert _values(chosen)["pieces"] == {"count": "2"}
    assert "gtin" not in _values(chosen)
    product = (await _accept(admin_client, chosen))["product_id"]
    saved = (await admin_client.get(f"{API}/products/{product}")).json()
    assert (Decimal(saved["pack_qty"]), saved["pack_count"]) == (24, 2)


async def test_each_size_is_its_own_product_found_again(admin_client, no_network):
    plain = [variant("12 oz", "11", "6.25"), variant("24 oz", "22", "11.00")]
    first = await _clip(admin_client, group(*plain))
    first = (await _choose(admin_client, first, "11")).json()
    product = (await _accept(admin_client, first))["product_id"]
    # The other size is not that product; the same one is, chosen or named by the address.
    again = await _clip(admin_client, group(*plain), images=[])
    assert again["match"]["strong"] is None
    other = (await _choose(admin_client, again, "22")).json()
    assert other["match"]["strong"] is None
    same = (await _choose(admin_client, again, "11")).json()
    assert same["match"]["strong"]["product_id"] == product
    named = await _clip(admin_client, group(*plain), url=f"{URL}?variant=11")
    assert named["match"]["strong"]["product_id"] == product
    # Only one of the two waiting for this size is left.
    old = (await admin_client.get(f"{API}/product-proposals/{again['id']}")).json()
    assert old["status"] == "superseded"


@pytest.mark.parametrize("first", [True, False])
async def test_a_helpers_answer_never_mixes_sizes(admin_client, helper, no_network, first):
    """Which size a looked-up page describes can't be told, before choosing or after."""
    proposal = await _clip(admin_client)
    asked = await ask(admin_client, proposal["id"])
    if first:
        await _choose(admin_client, proposal, f"0{LARGE}")
    r = await post_answer(helper, answer(asked["id"]))  # says 1.5 kg
    assert r.json()["outcome"] == "merged", r.text
    url = f"{API}/product-proposals/{proposal['id']}"
    fields = (await admin_client.get(url)).json()["fields"]
    if first:
        assert fields["pack"]["value"] == {"qty": "24", "unit": "oz"}
        assert fields["pack"]["alternatives"] == []
    else:
        assert "pack" not in fields
    brands = [fields["brand"]["value"], *(a["value"] for a in fields["brand"]["alternatives"])]
    assert "Larkfield" in brands  # what holds for every size is kept


async def test_a_size_the_page_does_not_list_is_refused(admin_client, no_network):
    proposal = await _clip(admin_client)
    r = await _choose(admin_client, proposal, "99")
    assert (r.status_code, r.json()["error"]["code"]) == (422, "unknown_size")
    single = await _clip(admin_client, {"@type": "Product", "name": "Rye 500 g"}, url=f"{URL}-rye")
    assert (single["sizes"], single["fields"]["pack"]["value"]["qty"]) == ([], "500")
    assert (await _choose(admin_client, single, "other")).status_code == 422
    chosen = (await _choose(admin_client, proposal, "11x")).status_code
    assert chosen == 422


async def test_a_stores_page_with_sizes_is_read_as_before(admin_client, no_network):
    proposal = await _clip(admin_client, maker=None, without_store=True)
    assert (proposal["sizes"], proposal["chosen_size"]) == ([], None)
    assert _values(proposal)["pack"] == {"qty": "12", "unit": "oz"}


def read(*blocks: dict, url: str = URL) -> list[sizes.Size]:
    return sizes.read(url, [json.dumps(b) for b in blocks], set())


@pytest.mark.parametrize(
    ("name", "pack", "bundle", "count"),
    [
        ("Oats 500 g", {"qty": "500", "unit": "g"}, False, None),
        ("Oats, 12 oz (2-pack)", {"qty": "12", "unit": "oz"}, True, 2),
        ("Case of 6 cans, 330 ml", {"qty": "330", "unit": "ml"}, True, 6),
        ("Cola 6 x 330 ml", {"qty": "330", "unit": "ml"}, True, 6),
        ("Breakfast bundle", None, True, None),
        ("Oats, pack of 1", None, False, None),
        ("Bars, 12 ct", {"qty": "12", "unit": "each"}, False, None),
    ],
)
def test_a_name_says_its_size_and_whether_it_is_a_bundle(name, pack, bundle, count):
    got = read({"@type": "ProductGroup", "name": "x", "hasVariant": {"name": name}})[0]
    assert (got.pack, got.bundle, got.count) == (pack, bundle, count)


def test_sizes_listed_apart_and_by_reference():
    small = {**SIZES[0], "@id": "#a", "isVariantOf": {"@id": "#g"}}
    large = {**SIZES[1], "@id": "#b", "isVariantOf": {"@id": "#g"}}
    apart = read({"@graph": [{"@type": "ProductGroup", "@id": "#g", "name": "x"}, small, large]})
    refs = [{"@id": "#a"}, {"@id": "#b"}]
    by_ref = read({"@graph": [{"@type": "ProductGroup", "hasVariant": refs}, small, large]})
    assert [s.item_number for s in apart] == [s.item_number for s in by_ref] == ["11", "22"]


def test_a_bundle_that_prints_its_total_is_not_counted_twice():
    found = read(group(variant("12 oz", "1", "6"), variant("24 oz (pack of 2)", "2", "12")))
    assert found[1].pack == {"qty": "12", "unit": "oz"}


def test_a_bundle_that_says_what_each_holds_keeps_it():
    """12 oz is sold alone, and two of 24 oz aren't a printed total of two 12 oz."""
    for over in ({}, {"size": "24 oz"}):
        found = sizes.read(
            URL, [json.dumps(group(SIZES[0], variant("2 x 24 oz", "44", "20.00", **over)))], set()
        )
        pair = next(s for s in found if s.item_number == "44")
        assert (pair.pack, pair.bundle, pair.count) == ({"qty": "24", "unit": "oz"}, True, 2)


def test_a_lone_product_sold_as_a_bundle_asks_too():
    assert sizes.asks(read({"@type": "Product", "name": "Plum jam, 2 jars"}))
    assert read({"@type": "Product", "name": "Plum jam 12 oz"}) == []


def test_a_flavour_keeps_its_own_name():
    found = read(group(variant("Plain", "1", "6"), variant("Honey", "2", "6")))
    out = sizes.only_of(found[1], None, found, [], URL)
    assert next(c.value for c in out if c.field == "title") == "Stone-cut Oats - Honey"


@pytest.mark.parametrize(
    "block",
    [
        "{",
        "[]",
        '"x"',
        '{"hasVariant": [1, null, {"@id": "#x"}]}',
        '{"hasVariant": [{"size": {}}]}',
    ],
)
def test_odd_data_lists_nothing(block):
    assert sizes.read(URL, [block], set()) == []


def test_another_sites_address_is_not_a_sizes():
    elsewhere = variant("12 oz", "1", "6", offers={"url": "https://elsewhere.example.test/x"})
    found = read(group(elsewhere, SIZES[1]))
    assert found[0].url is None
    assert sizes.address(found[0], found, URL) == f"{URL}#1"
