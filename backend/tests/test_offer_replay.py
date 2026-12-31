"""The replay counts what each page would have offered at the time (04, 2D; #590).

Vendors, products and wording are invented."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.db import get_sessionmaker
from app.services import naming_words, resolution
from app.services.offer_replay import Tally, _cases, replay
from tests.catalog_helpers import make_ingredient, make_product
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase

START = datetime(2026, 5, 1, 12, tzinfo=UTC)


async def test_each_wording_is_asked_again_with_what_was_known_then(
    admin_client, admin, owner_conn
):
    loc = await make_location(admin_client, "Harbor Grocer", "Harbor Grocer")
    jam = await make_ingredient(admin_client, "plum jam")
    bar = await make_ingredient(admin_client, "snack bar")
    products = {
        "jam": await make_product(admin_client, jam["id"], "Plum jam", brand="Fernhill"),
        "bar": await make_product(admin_client, bar["id"], "Oat square", brand="Quillon"),
        "late": await make_product(admin_client, jam["id"], "Plum jam jar"),
        "open": await make_product(admin_client, bar["id"], "Rye square"),
        "gone": await make_product(admin_client, bar["id"], "Bran square"),
    }

    async def product_at(key: str, day: int) -> None:
        await owner_conn.execute(
            "UPDATE product SET created_at = $1 WHERE id = $2",
            START + timedelta(days=day),
            uuid.UUID(products[key]["id"]),
        )

    async def answered(text: str, key: str, day: int, *, read: int | None = None) -> None:
        pid = await make_receipt_purchase(
            admin.id, loc["id"], [{"raw_text": text, "line_total": "3.00"}]
        )
        line = (await admin_client.get(f"/api/v1/purchases/{pid}")).json()["lines"][0]
        r = await admin_client.post(
            f"/api/v1/purchases/{pid}/lines/{line['id']}/resolve",
            json={"product_id": products[key]["id"]},
        )
        assert r.status_code == 200, r.text
        await owner_conn.execute(
            "UPDATE receipt_alias SET created_at = $1 WHERE raw_text_norm = $2",
            START + timedelta(days=day),
            text,
        )
        await owner_conn.execute(
            "UPDATE purchase SET created_at = $1 WHERE id = $2",
            START + timedelta(days=day if read is None else read),
            uuid.UUID(pid),
        )

    await owner_conn.execute("UPDATE ingredient SET created_at = $1", START)
    await product_at("jam", 0)
    await product_at("bar", 0)
    await product_at("late", 5)
    await product_at("open", 7)
    await product_at("gone", 0)
    await answered("PLUM JAM", "jam", 1)  # both pages; the later jar isn't there yet
    await answered("QLN SQR", "bar", 2)  # neither page
    await answered("QLN SQR DARK", "bar", 3)  # review, by the wording learned the day before
    await answered("PLUM JAM JAR", "late", 5)  # made for the answer
    await answered("RYE SQR", "open", 8, read=6)  # made while its receipt waited
    await answered("BRAN SQR", "gone", 9)  # turned off since
    await owner_conn.execute(
        "UPDATE product SET active = false WHERE id = $1", uuid.UUID(products["gone"]["id"])
    )

    async with get_sessionmaker()() as db:
        found = await replay(db)
    assert (found.answered, found.made_new, found.existing) == (6, 1, 3)
    assert (found.unclear, found.retired) == (1, 1)
    assert found.pages == {
        "review": Tally(first=2, top=2, nothing=1),
        "to_identify": Tally(first=1, top=1, nothing=2),
    }


async def test_the_receipt_asked_about_is_the_first_one_read_not_the_oldest_shop(
    admin_client, admin, owner_conn
):
    loc = await make_location(admin_client, "Harbor Grocer", "Harbor Grocer")
    jam = await make_ingredient(admin_client, "plum jam")
    jar = await make_product(admin_client, jam["id"], "Plum jam")
    # Bought on day 9 and read on day 10; the shop of day 1 was read on day 20.
    for shopped, read, price in ((9, 10, "3.00"), (1, 20, "7.00")):
        pid = await make_receipt_purchase(
            admin.id,
            loc["id"],
            [{"raw_text": "PLUM JAM", "line_total": price}],
            purchased_at=START + timedelta(days=shopped),
        )
        line = (await admin_client.get(f"/api/v1/purchases/{pid}")).json()["lines"][0]
        r = await admin_client.post(
            f"/api/v1/purchases/{pid}/lines/{line['id']}/resolve", json={"product_id": jar["id"]}
        )
        assert r.status_code == 200, r.text
        await owner_conn.execute(
            "UPDATE purchase SET created_at = $1 WHERE id = $2",
            START + timedelta(days=read),
            uuid.UUID(pid),
        )
    await owner_conn.execute("UPDATE receipt_alias SET created_at = $1", START + timedelta(days=11))
    async with get_sessionmaker()() as db:
        [case] = await _cases(db)
    assert case.line.line_total == Decimal("3.00")


async def test_a_price_voided_later_and_a_name_added_later_are_read_as_they_were(
    admin_client, owner_conn
):
    loc = await make_location(admin_client, "Harbor Grocer", "Harbor Grocer")
    jam = await make_ingredient(admin_client, "plum jam")
    jar = await make_product(admin_client, jam["id"], "Plum jam", pack_qty="100", pack_unit="g")
    r = await admin_client.post(
        "/api/v1/price-observations",
        json={
            "product_id": jar["id"],
            "vendor_location_id": loc["id"],
            "price": "4.00",
            "qty": "100",
            "unit": "g",
        },
    )
    assert r.status_code == 201, r.text
    seen = datetime.now(UTC)
    r = await admin_client.post(
        f"/api/v1/price-observations/{r.json()['id']}/void", json={"reason": "typed wrong"}
    )
    assert r.status_code in (200, 201), r.text
    await make_product(admin_client, jam["id"], "Zephyrine preserve")

    product_id = uuid.UUID(jar["id"])
    async with get_sessionmaker()() as db:
        median = resolution.recent_median_unit_price
        assert await median(db, product_id) is None
        assert await median(db, product_id, seen) == Decimal("0.04")
        assert await median(db, product_id, seen - timedelta(days=1)) is None
        assert (await naming_words.load(db)).vocabulary.knows("zephyrine")
        assert not (await naming_words.load(db, seen)).vocabulary.knows("zephyrine")
