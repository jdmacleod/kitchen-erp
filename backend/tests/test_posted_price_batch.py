"""Posted prices waiting, one row per product and vendor, recorded in one step (04, 2N;
#591). Vendors, products and prices are invented."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.db import get_sessionmaker
from app.core.ids import new_id
from app.models import ListingPriceChange, VendorListing
from app.services import pricebook
from app.services.posted_price_changes import reasons
from tests.pricebook_helpers import make_location, make_product

URL = "/api/v1/listing-price-changes"
START = datetime(2026, 6, 1, 12, tzinfo=UTC)


def change(amount: str, qty: str = "1", unit: str = "each") -> dict:
    return {"amount": Decimal(amount), "qty": Decimal(qty), "unit": unit}


@pytest.mark.parametrize(
    ("now", "was", "expected"),
    [
        (change("3.00"), ("2.00", "1", "each"), []),  # exactly 1.5 times
        (change("3.0001"), ("2.00", "1", "each"), ["much_higher"]),
        (change("2.00"), ("3.00", "1", "each"), []),  # exactly 1/1.5
        (change("1.9999"), ("3.00", "1", "each"), ["much_lower"]),
        (change("6.00", "2", "lb"), ("2.00", "1", "lb"), []),  # 3.00 for one pound
        (change("6.0002", "2", "lb"), ("2.00", "1", "lb"), ["much_higher"]),
        (change("2.00", unit="lb"), ("2.00", "1", "each"), ["different_unit"]),
        (change("2.00"), None, ["no_earlier_price"]),
    ],
)
def test_only_a_large_move_or_nothing_to_compare_with_is_worth_a_look(now, was, expected):
    before = (Decimal(was[0]), Decimal(was[1]), was[2]) if was else None
    assert reasons(now, before, True) == expected
    assert reasons(now, before, False) == [*expected, "no_store"]


@pytest.fixture
async def market(admin_client) -> dict:
    return await make_location(admin_client, "Juniper Market", "Juniper Market")


async def waiting(
    client, user, store: dict, name: str, was: str | None, *amounts: str
) -> tuple[dict, list[str]]:
    """A product with a listing at the store's vendor, a posted price recorded on day 0
    and one change seen each day after, inserted newest first."""
    product = await make_product(client, name, name)
    async with get_sessionmaker()() as db:
        listing = VendorListing(
            id=new_id(),
            vendor_id=uuid.UUID(store["vendor"]["id"]),
            product_id=uuid.UUID(product["id"]),
            canonical_url=f"https://shop.example.test/p/{product['id']}",
            title=name,
            last_captured_at=START,
        )
        db.add(listing)
        await db.flush()
        if was is not None:
            await pricebook.observe(
                db,
                product_id=uuid.UUID(product["id"]),
                vendor_location_id=uuid.UUID(store["id"]),
                price=Decimal(was),
                qty=Decimal("1"),
                unit="each",
                source="listing",
                listing_id=listing.id,
                entered_by=user,
                observed_at=START,
            )
        ids = {}
        for day in range(len(amounts), 0, -1):
            ids[day] = new_id()
            db.add(
                ListingPriceChange(
                    id=ids[day],
                    listing_id=listing.id,
                    amount=Decimal(amounts[day - 1]),
                    qty=Decimal("1"),
                    unit="each",
                    seen_at=START + timedelta(days=day),
                )
            )
            await db.flush()
        await db.commit()
    return product, [str(ids[day]) for day in sorted(ids)]


async def rows(client) -> dict[str, dict]:
    r = await client.get(f"{URL}/rows")
    assert r.status_code == 200, r.text
    return {row["product_name"]: row for row in r.json()["items"]}


def body(action: str, *ids: str, store: dict | None = None) -> dict:
    at = store["id"] if store else None
    return {"action": action, "changes": [{"id": i, "vendor_location_id": at} for i in ids]}


async def recorded(conn, product: dict) -> list[tuple[str, int]]:
    """The product's posted prices since day 0, in the order they were recorded."""
    found = await conn.fetch(
        "SELECT price, observed_at FROM price_observation WHERE product_id = $1 "
        "AND observed_at > $2 ORDER BY created_at, id",
        uuid.UUID(product["id"]),
        START,
    )
    return [(str(r["price"]), (r["observed_at"] - START).days) for r in found]


async def test_three_changes_make_one_row_and_three_observations_in_date_order(
    admin_client, admin, market, owner_conn
):
    oats, ids = await waiting(admin_client, admin, market, "Oats", "2.00", "2.10", "2.20", "2.30")
    row = (await rows(admin_client))["Oats"]
    assert [c["id"] for c in row["changes"]] == ids
    assert (row["was_amount"], row["reasons"]) == ("2.0000", ["no_store"])
    # Sent newest first, recorded oldest first, each dated when it was seen.
    r = await admin_client.post(f"{URL}/decide", json=body("record", *reversed(ids), store=market))
    assert r.json() == {"decided": 3, "skipped": []}
    assert await recorded(owner_conn, oats) == [("2.1000", 1), ("2.2000", 2), ("2.3000", 3)]
    assert await rows(admin_client) == {}


async def test_one_change_worth_a_look_makes_the_whole_row_so(
    admin_client, admin, market, owner_conn
):
    await waiting(admin_client, admin, market, "Oats", "2.00", "2.10", "9.00")
    await waiting(admin_client, admin, market, "Barley", "2.00", "2.10")
    await waiting(admin_client, admin, market, "Rye", None, "2.10")
    await owner_conn.execute(
        "INSERT INTO purchase (id, vendor_location_id, purchased_at, total, status, source, "
        "entered_by, flags) VALUES ($1, $2, now(), 1, 'committed', 'manual', $3, '{}')",
        uuid.uuid4(),
        uuid.UUID(market["id"]),
        admin.id,
    )
    found = await rows(admin_client)
    assert {name: row["reasons"] for name, row in found.items()} == {
        "Oats": ["much_higher"],
        "Barley": [],
        "Rye": ["no_earlier_price"],
    }
    # The store last bought from is offered.
    assert {row["vendor_location_id"] for row in found.values()} == {market["id"]}


async def test_a_price_that_only_went_on_sale_is_not_counted_as_changed(
    admin_client, admin, market, owner_conn
):
    """Home counts products whose price moved, as the page groups them (#712)."""

    async def home() -> list[str]:
        items = (await admin_client.get("/api/v1/inbox")).json()["items"]
        return [i["title"] for i in items if i["kind"] == "posted_prices"]

    _, [same] = await waiting(admin_client, admin, market, "Rye", "2.00", "2.00")
    await owner_conn.execute(
        "UPDATE listing_price_change SET is_promo = true WHERE id = $1", uuid.UUID(same)
    )
    assert await home() == ["Sale labels changed on 1 product"]
    # Seen at two prices, one the recorded one: one product, and its price did move.
    await waiting(admin_client, admin, market, "Oats", "2.00", "2.10", "2.00")
    await waiting(admin_client, admin, market, "Spelt", None, "3.00")
    assert await home() == ["Posted prices changed on 2 products"]
    found = await rows(admin_client)
    assert {n: (r["price_changed"], r["was_promo"]) for n, r in found.items()} == {
        "Rye": (False, False),
        "Oats": (True, False),
        "Spelt": (True, None),
    }


async def test_what_cannot_be_recorded_is_named_and_the_rest_go_on(
    admin_client, admin, market, owner_conn
):
    oats, [first] = await waiting(admin_client, admin, market, "Oats", "2.00", "2.10")
    barley, [second] = await waiting(admin_client, admin, market, "Barley", "2.00", "2.20")
    unknown = str(uuid.uuid4())
    payload = body("record", first, second, unknown, store=market)
    payload["changes"][0]["vendor_location_id"] = None  # no purchase says which store
    r = await admin_client.post(f"{URL}/decide", json=payload)
    assert r.status_code == 200 and r.json()["decided"] == 1
    assert [(s["id"], s["product_name"], s["code"]) for s in r.json()["skipped"]] == [
        (first, "Oats", "location_required"),
        (unknown, None, "not_found"),
    ]
    assert await recorded(owner_conn, oats) == []
    assert await recorded(owner_conn, barley) == [("2.2000", 1)]
    # The one left out is still waiting; the same request again records nothing twice.
    assert list(await rows(admin_client)) == ["Oats"]
    r = await admin_client.post(f"{URL}/decide", json=body("record", second, store=market))
    assert r.json()["decided"] == 0 and r.json()["skipped"][0]["code"] == "already_decided"
    assert len(await recorded(owner_conn, barley)) == 1


async def test_a_price_the_database_refuses_is_left_out_and_the_rest_go_on(
    admin_client, admin, market, owner_conn
):
    oats, [huge] = await waiting(admin_client, admin, market, "Oats", "2.00", "2.10")
    barley, [fine] = await waiting(admin_client, admin, market, "Barley", "2.00", "2.20")
    await owner_conn.execute(
        "UPDATE ingredient SET canonical_unit = 'each' WHERE id = $1",
        uuid.UUID(oats["ingredient"]["id"]),
    )
    # Two dollars for next to nothing: too large a price for one to be stored.
    await owner_conn.execute(
        "UPDATE listing_price_change SET qty = 0.00000001 WHERE id = $1", uuid.UUID(huge)
    )
    r = await admin_client.post(f"{URL}/decide", json=body("record", huge, fine, store=market))
    assert r.status_code == 200, r.text
    assert r.json()["decided"] == 1
    assert [(s["id"], s["code"]) for s in r.json()["skipped"]] == [(huge, "not_recordable")]
    assert await recorded(owner_conn, oats) == []
    assert await recorded(owner_conn, barley) == [("2.2000", 1)]
    assert list(await rows(admin_client)) == ["Oats"]  # still waiting for a person


async def test_two_requests_at_once_record_each_change_once(
    admin_client, admin, market, owner_conn
):
    oats, ids = await waiting(admin_client, admin, market, "Oats", "2.00", "2.10", "2.20")
    sent = body("record", *ids, store=market)
    replies = await asyncio.gather(
        *(admin_client.post(f"{URL}/decide", json=sent) for _ in range(2))
    )
    assert sum(r.json()["decided"] for r in replies) == 2
    assert await recorded(owner_conn, oats) == [("2.1000", 1), ("2.2000", 2)]


async def test_only_the_changes_named_are_decided_and_a_rejected_one_records_nothing(
    admin_client, admin, market, owner_conn
):
    oats, [first, later] = await waiting(
        admin_client, admin, market, "Oats", "2.00", "2.10", "2.20"
    )
    r = await admin_client.post(f"{URL}/decide", json=body("reject", first))
    assert r.json() == {"decided": 1, "skipped": []}
    assert await recorded(owner_conn, oats) == []
    assert [c["id"] for c in (await rows(admin_client))["Oats"]["changes"]] == [later]
