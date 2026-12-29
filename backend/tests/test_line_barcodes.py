"""Barcodes printed in receipt lines (04, 2K, criterion 72c; #456).

The grocer, its receipts and its products are invented; every barcode but the GS1
example is made up, with a computed check digit.
"""

from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest

from app.catalog import receipt_codes
from app.catalog.identifiers import check_digit
from tests.catalog_helpers import seed_units_via_service
from tests.pricebook_helpers import make_location, make_product
from tests.resolution_helpers import make_receipt_purchase
from tests.test_resolution import resolve

SEEDS = "5012345678900"  # the GS1 example number
NAMING = "/api/v1/to-identify/name-products"


def code(body: str) -> str:
    digits = body.replace(" ", "")
    return digits + str(check_digit(digits))


OTHER = code("50123 45678 91")


def _item(text: str, total: str = "3.00") -> dict:
    return {"raw_text": text, "line_total": total, "qty": "1", "unit": "each"}


@pytest.mark.parametrize(
    ("raw", "barcode"),
    [
        (f"FENNEL SEEDS-{SEEDS} 1 PC /PC", SEEDS),
        (f"FENNEL SEEDS {SEEDS} {SEEDS}", SEEDS),  # printed twice is still one
        (f"FENNEL SEEDS {SEEDS} {OTHER}", None),
        (f"FENNEL SEEDS {SEEDS[:-1]}1", None),  # a wrong check digit
        (f"CTR CHEESE {code('20412 30034 9')}", None),  # a weighed-item label
        (f"STORE LABEL {code('40000 00123 4')}", None),  # an in-store UPC-A
        (f"STORE LABEL {code('21000 00012 34')}", None),  # an in-store EAN-13
        (f"COUPON {code('50000 00123 4')}", None),
        (f"COUPON {code('99000 00012 34')}", None),
        (f"PLUMS {code('00000 00040 1')}", None),  # a short in-store number, padded
        (f"CASE {code('95012 34567 890')}", None),  # a variable-measure case
        ("FENNEL SEEDS 3.00", None),
    ],
)
def test_only_one_barcode_that_names_a_product_is_read(raw, barcode):
    assert receipt_codes.product_barcode(raw) == (barcode and barcode.zfill(14))


async def _saved(owner_conn, value: str = SEEDS) -> list[tuple]:
    rows = await owner_conn.fetch(
        "SELECT product_id::text, scheme, vendor_id, source FROM product_identifier "
        "WHERE value = $1",
        value.zfill(14),
    )
    return [tuple(r) for r in rows]


async def _choose(client, purchase: str, line: dict, product: dict) -> dict:
    r = await client.post(
        f"/api/v1/purchases/{purchase}/lines/{line['id']}/resolve",
        json={"product_id": product["id"]},
    )
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["lines"] if x["id"] == line["id"])


async def test_a_chosen_product_without_a_barcode_is_asked_and_only_a_click_saves_it(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    seeds = await make_product(admin_client, "Fennel seeds", "Fennel seeds 100 g")
    pid = await make_receipt_purchase(admin.id, loc["id"], [_item(f"FENNEL SEEDS-{SEEDS}")])
    [line] = (await resolve(admin_client, pid, db_session))["lines"]
    assert (line["barcode"], line["barcode_offered"]) == (SEEDS, False)
    url = f"/api/v1/purchases/{pid}/lines/{line['id']}/remember-barcode"
    r = await admin_client.post(url)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "no_barcode")

    line = await _choose(admin_client, pid, line, seeds)
    assert (line["barcode"], line["barcode_offered"]) == (SEEDS, True)
    assert await _saved(owner_conn) == []  # choosing the product saves nothing

    r = await admin_client.post(url)
    assert r.status_code == 200, r.text
    assert r.json() == {"barcode": SEEDS, "product_id": seeds["id"]}
    assert await _saved(owner_conn) == [(seeds["id"], "gtin", None, "receipt")]
    [line] = (await admin_client.get(f"/api/v1/purchases/{pid}")).json()["lines"]
    assert (line["barcode"], line["barcode_offered"]) == (None, False)

    # Another store's receipt that prints it is identified by it.
    other = await make_location(admin_client, "Plain Grocer", "Plain Grocer")
    later = await make_receipt_purchase(admin.id, other["id"], [_item(f"SEEDS {SEEDS}")])
    [line] = (await resolve(admin_client, later, db_session))["lines"]
    assert line["resolution"] == "identifier" and line["product"]["id"] == seeds["id"]


async def test_a_barcode_that_is_taken_or_not_needed_is_refused(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    holder = await make_product(admin_client, "Fennel seeds", "Fennel seeds 100 g", barcode=SEEDS)
    plain = await make_product(admin_client, "Caraway", "Caraway seeds")
    coded = await make_product(
        admin_client, "Rose water", "Rose water", barcode=code("50123 45678 92")
    )
    pid = await make_receipt_purchase(
        admin.id, loc["id"], [_item(f"SEEDS {SEEDS}"), _item(f"ROSE WATER {OTHER}")]
    )
    lines = (await resolve(admin_client, pid, db_session))["lines"]
    first = await _choose(admin_client, pid, lines[0], plain)
    second = await _choose(admin_client, pid, lines[1], coded)
    assert (first["barcode"], first["barcode_offered"]) == (None, False)
    assert (second["barcode"], second["barcode_offered"]) == (OTHER, False)

    base = f"/api/v1/purchases/{pid}/lines"
    r = await admin_client.post(f"{base}/{first['id']}/remember-barcode")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "identifier_taken")
    assert r.json()["error"]["details"]["product_id"] == holder["id"]
    r = await admin_client.post(f"{base}/{second['id']}/remember-barcode")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "has_barcode")
    r = await admin_client.post(f"{base}/{uuid.uuid4()}/remember-barcode")
    assert r.status_code == 404


async def _commit(client, admin, db_session, loc: dict, lines: list[dict]) -> str:
    pid = await make_receipt_purchase(admin.id, loc["id"], lines)
    await resolve(client, pid, db_session)
    r = await client.post(f"/api/v1/purchases/{pid}/commit")
    assert r.status_code == 200, r.text
    return pid


async def test_the_queue_asks_after_an_answer(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    seeds = await make_product(admin_client, "Fennel seeds", "Fennel seeds 100 g")
    pid = await _commit(admin_client, admin, db_session, loc, [_item(f"FENNEL SEEDS-{SEEDS}")])
    [group] = (await admin_client.get("/api/v1/to-identify")).json()["items"]
    assert group["barcode"] == SEEDS
    r = await admin_client.post(
        "/api/v1/to-identify/apply",
        json={
            "vendor_id": group["vendor"]["id"],
            "raw_text_norm": group["raw_text_norm"],
            "product_id": seeds["id"],
        },
    )
    assert r.json() == {
        "applied": 1,
        "barcode_offer": {
            "purchase_id": pid,
            "line_id": group["lines"][0]["line_id"],
            "barcode": SEEDS,
        },
    }
    assert await _saved(owner_conn) == []


async def test_a_group_with_a_line_that_prints_two_barcodes_offers_none(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    seeds = await make_product(admin_client, "Fennel seeds", "Fennel seeds 100 g")
    # Read alike, as the queue groups them, but the second row printed two barcodes.
    lines = [
        {**_item("FENNEL SEEDS"), "printed_text": f"FENNEL SEEDS {SEEDS} 3.00"},
        {**_item("FENNEL SEEDS"), "printed_text": f"FENNEL SEEDS {SEEDS} {OTHER} 3.00"},
    ]
    await _commit(admin_client, admin, db_session, loc, lines)
    [group] = (await admin_client.get("/api/v1/to-identify")).json()["items"]
    assert (group["line_count"], group["barcode"]) == (2, None)
    r = await admin_client.post(
        "/api/v1/to-identify/apply",
        json={
            "vendor_id": group["vendor"]["id"],
            "raw_text_norm": group["raw_text_norm"],
            "product_id": seeds["id"],
        },
    )
    assert r.json() == {"applied": 2, "barcode_offer": None}


async def test_two_answers_at_once_save_one_barcode(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    seeds = await make_product(admin_client, "Fennel seeds", "Fennel seeds 100 g")
    urls = []
    for printed in (SEEDS, OTHER):
        pid = await make_receipt_purchase(admin.id, loc["id"], [_item(f"SEEDS {printed}")])
        [line] = (await resolve(admin_client, pid, db_session))["lines"]
        await _choose(admin_client, pid, line, seeds)
        urls.append(f"/api/v1/purchases/{pid}/lines/{line['id']}/remember-barcode")
    answers = await asyncio.gather(*(admin_client.post(u) for u in urls))
    assert sorted(r.status_code for r in answers) == [200, 409]
    assert len(await _saved(owner_conn, SEEDS) + await _saved(owner_conn, OTHER)) == 1


def _row(group: dict, name: str, **extra) -> dict:
    return {
        "vendor_id": group["vendor"]["id"],
        "raw_text_norm": group["raw_text_norm"],
        "name": name,
        "ingredient": {
            "name": "fennel seeds",
            "category": "spice",
            "canonical_unit": "g",
            "keep_name": True,
        },
        **extra,
    }


async def test_naming_saves_the_barcode_only_when_the_row_sends_it(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    await seed_units_via_service(db_session)
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    await _commit(admin_client, admin, db_session, loc, [_item(f"FENNEL SEEDS-{SEEDS}")])
    [group] = (await admin_client.get("/api/v1/to-identify/naming")).json()["items"]
    assert (group["barcode"], group["name"]) == (SEEDS, "Fennel seeds")
    r = await admin_client.post(NAMING, json={"rows": [_row(group, "Fennel seeds")]})
    assert r.json()["results"][0]["error"] is None, r.text
    assert await _saved(owner_conn) == []


async def test_two_rows_with_one_barcode_make_one_product_and_claim_other_stores_lines(
    admin_client, admin, db_session, owner_conn: asyncpg.Connection
):
    await seed_units_via_service(db_session)
    loc = await make_location(admin_client, "Larkspur Grocers", "Larkspur Harbour")
    other = await make_location(admin_client, "Plain Grocer", "Plain Grocer")
    lines = [_item(f"FENNEL SEEDS-{SEEDS}"), _item(f"SEEDS FENNEL LG-{SEEDS}", "6.00")]
    await _commit(admin_client, admin, db_session, loc, lines)
    await _commit(admin_client, admin, db_session, other, [_item(f"SPICE {SEEDS}")])
    groups = (await admin_client.get("/api/v1/to-identify/naming")).json()["items"]
    here = [g for g in groups if g["vendor"]["id"] == loc["vendor"]["id"]]
    assert len(groups) == 3 and len(here) == 2
    rows = [_row(g, f"Fennel seeds {n}", barcode=g["barcode"]) for n, g in enumerate(here)]
    results = (await admin_client.post(NAMING, json={"rows": rows})).json()["results"]
    assert [(x["error"], x["applied"]) for x in results] == [(None, 1), (None, 1)]
    assert results[0]["product_id"] == results[1]["product_id"]
    assert [row[0] for row in await _saved(owner_conn)] == [results[0]["product_id"]]
    assert (await admin_client.get("/api/v1/to-identify")).json()["items"] == []
