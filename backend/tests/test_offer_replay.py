"""The replay counts what each page would have offered at the time (04, 2D; #590).

Vendors, products and wording are invented."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.core.db import get_sessionmaker
from app.services.offer_replay import Tally, replay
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
    }

    async def product_at(key: str, day: int) -> None:
        await owner_conn.execute(
            "UPDATE product SET created_at = $1 WHERE id = $2",
            START + timedelta(days=day),
            uuid.UUID(products[key]["id"]),
        )

    async def answered(text: str, key: str, day: int) -> None:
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

    await product_at("jam", 0)
    await product_at("bar", 0)
    await product_at("late", 5)
    await answered("PLUM JAM", "jam", 1)  # both pages; the later jar isn't there yet
    await answered("QLN SQR", "bar", 2)  # neither page
    await answered("QLN SQR DARK", "bar", 3)  # review, by the wording learned the day before
    await answered("PLUM JAM JAR", "late", 5)  # made for the answer

    async with get_sessionmaker()() as db:
        found = await replay(db)
    assert (found.answered, found.made_new, found.existing) == (4, 1, 3)
    assert found.pages == {
        "review": Tally(first=2, top=2, nothing=1),
        "to_identify": Tally(first=1, top=1, nothing=2),
    }
