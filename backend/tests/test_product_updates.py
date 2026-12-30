"""A lookup asks only about a real change, and only once (04, 2N; #588).

Every product, brand, store and code is invented.
"""

from __future__ import annotations

import base64
import io
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image

from app.core.db import get_sessionmaker
from app.core.ids import new_id
from app.models import ProductProposal
from app.schemas.products_interchange import FORMAT
from app.services import product_updates
from tests import test_products_helper as tph
from tests.pricebook_helpers import make_location, make_product
from tests.test_captures import UNKNOWN, with_check
from tests.test_listing_refresh import allow_fetch, listing, queue

helper = tph.helper
media_root = tph.media_root

PAGE = "https://shop.example.test/p/strong-flour"
OTHER = with_check("5 0123 4500 035")


def pack(qty: str, unit: str) -> dict:
    return {"field": "pack", "value": {"qty": qty, "unit": unit}, "source": "page_data"}


def gtin(code: str) -> dict:
    return {"field": "gtin", "value": code, "source": "page_data"}


def photo(shade: int) -> dict:
    out = io.BytesIO()
    Image.new("RGB", (320, 320), (shade, 120, 90)).save(out, "PNG")
    return {
        "data_base64": base64.b64encode(out.getvalue()).decode(),
        "source_url": "https://images.example.test/1.png",
        "attribution": "Example",
        "source_kind": "vendor_listing",
        "role": "product",
    }


@pytest.fixture
async def flour(admin_client, owner_conn, helper):
    store = await make_location(admin_client, "Juniper Market", "Juniper Market")
    await allow_fetch(admin_client, store["vendor"]["id"])
    product = await make_product(
        admin_client, "Flour", "Strong flour", brand="Larkfield", pack_qty="15", pack_unit="lb"
    )
    await listing(owner_conn, store["vendor"]["id"], product["id"], PAGE)
    return product


@pytest.fixture
def refresh(helper, flour, owner_conn):
    """One weekly refresh of the product's page, answered with these candidates."""
    weeks = iter(range(1, 50))

    async def run(*candidates: dict, photos: tuple[dict, ...] = ()) -> str:
        assert await queue(datetime.now(UTC) + timedelta(days=8 * next(weeks))) == 1
        request = await owner_conn.fetchval("SELECT id FROM lookup_request WHERE status = 'open'")
        return await send(helper, str(request), candidates, photos)

    return run


async def send(helper, request_id: str, candidates, photos=()) -> str:
    body = {
        "format": FORMAT,
        "request_id": request_id,
        "candidates": list(candidates),
        "photos": list(photos),
    }
    r = await tph.post_answer(helper, json.dumps(body))
    assert r.status_code == 200, r.text
    return r.json()["outcome"]


async def pending(client) -> list[dict]:
    r = await client.get("/api/v1/product-proposals")
    return [i for i in r.json()["items"] if i["kind"] == "product_update"]


async def decide(client, action: str) -> None:
    (update,) = await pending(client)
    body = {"json": {"action": "update"}} if action == "accept" else {}
    r = await client.post(f"/api/v1/product-proposals/{update['id']}/{action}", **body)
    assert r.status_code == 200, r.text


async def test_the_same_product_said_another_way_opens_nothing(admin_client, refresh):
    respelled = {"field": "brand", "value": "LARKFIELD®", "source": "page_data"}
    assert await refresh(pack("6.8", "kg"), respelled) == "no_change"
    assert await refresh(pack("1", "each")) == "no_change"
    assert await pending(admin_client) == []


async def test_a_real_change_opens_one_that_says_what_is_new(admin_client, refresh):
    assert await refresh(pack("6.8", "kg"), gtin(UNKNOWN)) == "update_opened"
    (update,) = await pending(admin_client)
    body = (await admin_client.get(f"/api/v1/product-proposals/{update['id']}")).json()
    assert body["whats_new"] == ["gtin"]


async def test_a_waiting_answer_is_not_asked_twice(admin_client, refresh):
    assert await refresh(pack("5", "lb")) == "update_opened"
    assert await refresh(pack("5.0", "lb")) == "no_change"
    assert len(await pending(admin_client)) == 1


@pytest.mark.parametrize("decision", ["reject", "accept"])
async def test_a_decided_answer_never_returns_but_another_value_does(
    admin_client, refresh, decision
):
    """Accepting keeps the product's own pack unless the person chose the found one, so
    the same page differs again next week: they answered that already."""
    assert await refresh(pack("5", "lb")) == "update_opened"
    await decide(admin_client, decision)
    assert await refresh(pack("5", "lb")) == "no_change"
    assert await refresh(pack("10", "lb")) == "update_opened"


async def test_a_new_field_beside_a_rejected_one_is_asked(admin_client, refresh):
    await refresh(pack("5", "lb"))
    await decide(admin_client, "reject")
    assert await refresh(pack("5", "lb"), gtin(OTHER)) == "update_opened"


async def test_what_was_ruled_out_is_not_written_beside_what_is_new(
    admin_client, owner_conn, refresh, flour
):
    """Accept writes what an update holds, so a rejected brand, or a word that is no
    brand, must not ride along with a new barcode."""
    await owner_conn.execute("UPDATE product SET brand = NULL")
    brand = {"field": "brand", "value": "Millstone", "source": "page_data"}
    assert await refresh(brand) == "update_opened"
    await decide(admin_client, "reject")
    assert await refresh(brand, gtin(OTHER)) == "update_opened"
    (update,) = await pending(admin_client)
    body = (await admin_client.get(f"/api/v1/product-proposals/{update['id']}")).json()
    assert body["whats_new"] == ["gtin"] and "brand" not in body["fields"]
    await decide(admin_client, "accept")
    organic = {"field": "brand", "value": "Organic", "source": "page_data"}
    assert await refresh(organic, gtin(UNKNOWN)) == "update_opened"
    await decide(admin_client, "accept")
    product = (await admin_client.get(f"/api/v1/products/{flour['id']}")).json()
    assert product["brand"] is None


async def test_pieces_go_with_the_size_they_came_with(admin_client, owner_conn, refresh):
    await owner_conn.execute("UPDATE product SET pack_qty = NULL, pack_unit = NULL")
    links = {"field": "pieces", "value": {"count": "5", "name": "link"}, "source": "page_data"}
    assert await refresh(pack("19", "oz")) == "update_opened"
    await decide(admin_client, "reject")
    assert await refresh(pack("19", "oz"), links) == "no_change"


async def test_a_photo_is_new_once(admin_client, refresh):
    assert await refresh(photos=(photo(10),)) == "update_opened"
    await decide(admin_client, "reject")
    assert await refresh(photos=(photo(10),)) == "no_change"
    assert await refresh(photos=(photo(10), photo(20))) == "update_opened"
    (update,) = await pending(admin_client)
    body = (await admin_client.get(f"/api/v1/product-proposals/{update['id']}")).json()
    assert len(body["photos"]) == 1 and body["whats_new"] == []


async def test_a_lookup_a_person_asks_for_may_bring_back_what_they_rejected(
    admin_client, helper, flour, refresh
):
    await refresh(pack("5", "lb"))
    await decide(admin_client, "reject")

    async def look_up() -> str:
        page = {"page_url": PAGE}
        r = await admin_client.post(f"/api/v1/products/{flour['id']}/look-up", json=page)
        assert r.status_code == 200, r.text
        return await send(helper, r.json()["id"], [pack("5", "lb")])

    assert await look_up() == "update_opened"
    assert await look_up() == "no_change"  # still waiting: not asked twice
    # Tidying up keeps what the person asked to see again.
    async with get_sessionmaker()() as db:
        assert (await product_updates.close_repeats(db, dry_run=False)).closed == 0
    assert len(await pending(admin_client)) == 1


async def test_closing_repeats_keeps_the_oldest_and_every_real_question(admin_client, flour):
    def update(minute: int, *candidates: dict, status: str = "pending") -> ProductProposal:
        fields = {
            c["field"]: {
                "value": c["value"],
                "source": c["source"],
                "alternatives": [],
                "conflict": False,
            }
            for c in candidates
        }
        return ProductProposal(
            id=new_id(),
            kind="product_update",
            product_id=uuid.UUID(flour["id"]),
            status=status,
            fields=fields,
            match={},
            created_at=datetime(2026, 11, 1, 9, minute, tzinfo=UTC),
        )

    rows = {
        "first": update(1, pack("5", "lb")),
        "repeat": update(2, pack("5.0", "lb")),
        "nothing": update(3, pack("6.8", "kg")),
        "real": update(4, pack("30", "lb")),
        "edited": update(7, {**pack("6.8", "kg"), "source": "person"}),
        "answered": update(5, pack("50", "lb")),
        "no": update(6, pack("50", "lb"), status="rejected"),
    }
    ids = {row.id: name for name, row in rows.items()}
    async with get_sessionmaker()() as db:
        db.add_all(rows.values())
        await db.commit()

    async def run(*, dry_run: bool) -> tuple[int, int]:
        async with get_sessionmaker()() as db:
            done = await product_updates.close_repeats(db, dry_run=dry_run)
        return done.closed, done.waiting

    async def left() -> set[str]:
        return {ids[uuid.UUID(i["id"])] for i in await pending(admin_client)}

    assert await run(dry_run=True) == (3, 6)
    assert await left() == {"first", "repeat", "nothing", "real", "edited", "answered"}
    assert await run(dry_run=False) == (3, 6)
    assert await left() == {"first", "real", "edited"}
    assert await run(dry_run=False) == (0, 3)
    closed = await admin_client.get(f"/api/v1/product-proposals/{rows['repeat'].id}")
    assert closed.json()["status"] == "superseded"
    assert closed.json()["result"] == {"closed": "nothing_new"}
