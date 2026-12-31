"""A second photo of a receipt already read is named in review (04, 2H; #602).
Every store and amount is invented."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import get_settings
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase

LINES = [{"raw_text": "OATS", "line_total": "4.00"}]


def at(hour: int, minute: int = 0) -> datetime:
    """A time on 2 May 2026 in the household's timezone."""
    return datetime(2026, 5, 2, hour, minute, tzinfo=ZoneInfo(get_settings().household_timezone))


@pytest.fixture
async def shop(admin_client) -> dict:
    return await make_location(admin_client, "Tideline Market", "Tideline Market")


async def same(client, purchase_id: str) -> list[str]:
    r = await client.get(f"/api/v1/purchases/{purchase_id}/same-receipt")
    assert r.status_code == 200, r.text
    return [i["id"] for i in r.json()["items"]]


async def test_the_same_store_date_and_total_match_and_nothing_else(admin_client, admin, shop):
    elsewhere = await make_location(admin_client, "Pellar Grocer", "Pellar Grocer")

    async def read(when: datetime, total: str = "4.00", store: dict = shop) -> str:
        return await make_receipt_purchase(
            admin.id, store["id"], LINES, purchased_at=when, total=total
        )

    first = await read(at(0))
    last = await read(at(23, 59))  # the same household day, whatever UTC says
    await read(at(0) - timedelta(minutes=1))
    await read(at(0) + timedelta(days=1))
    await read(at(12), total="4.01")
    await read(at(12), store=elsewhere)
    assert await same(admin_client, first) == [last]
    assert await same(admin_client, last) == [first]


async def test_a_commit_still_works_and_a_committed_purchase_is_not_asked_about(
    admin_client, admin, shop
):
    first = await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9))
    second = await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9))
    r = await admin_client.post(f"/api/v1/purchases/{first}/commit")
    assert r.status_code == 200, r.text
    assert await same(admin_client, first) == []
    assert await same(admin_client, second) == [first]


@pytest.mark.parametrize("flag", ["purchased_at_missing", "total_missing"])
async def test_a_date_or_total_nobody_read_matches_nothing(
    admin_client, admin, shop, owner_conn, flag
):
    first = await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9))
    second = await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9))
    await owner_conn.execute(
        "UPDATE purchase SET flags = $1 WHERE id = $2", [flag], uuid.UUID(second)
    )
    assert await same(admin_client, first) == [] == await same(admin_client, second)


async def test_a_removed_purchase_or_an_unknown_store_matches_nothing(
    admin_client, admin, shop, owner_conn
):
    first = await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9))
    second = await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9))
    await owner_conn.execute(
        "UPDATE purchase SET status = 'voided', voided_at = now(), voided_by = $1 WHERE id = $2",
        admin.id,
        uuid.UUID(second),
    )
    assert await same(admin_client, first) == []
    await owner_conn.execute(
        "UPDATE purchase SET status = 'draft', voided_at = NULL, voided_by = NULL, "
        "vendor_location_id = NULL"
    )
    assert await same(admin_client, first) == []


async def test_not_the_same_is_remembered_both_ways_and_goes_with_the_purchase(
    admin_client, admin, shop, owner_conn
):
    ids = [
        await make_receipt_purchase(admin.id, shop["id"], LINES, purchased_at=at(9 + n))
        for n in range(3)
    ]
    first, second, third = ids
    url = f"/api/v1/purchases/{second}/not-the-same"
    for _ in range(2):  # a second click changes nothing
        r = await admin_client.post(url, json={"other_id": first})
        assert r.status_code == 200, r.text
        assert [i["id"] for i in r.json()["items"]] == [third]
    assert await same(admin_client, first) == [third]
    assert (await admin_client.post(url, json={"other_id": second})).status_code == 422
    assert (await admin_client.post(url, json={"other_id": str(uuid.uuid4())})).status_code == 404
    r = await admin_client.post(f"/api/v1/purchases/{first}/remove")
    assert r.status_code == 200, r.text
    assert await owner_conn.fetchval("SELECT count(*) FROM purchase_distinct_pair") == 0


async def test_an_unknown_purchase_is_not_found(admin_client):
    r = await admin_client.get(f"/api/v1/purchases/{uuid.uuid4()}/same-receipt")
    assert r.status_code == 404
