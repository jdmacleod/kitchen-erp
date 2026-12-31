"""Queued lines resolve once their exact wording is learned at their store (04, 2D; #589).

Every store, product and figure here is invented.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.db import get_sessionmaker
from app.services import resolution
from app.services.resolution import set_ranker
from app.services.waiting_lines import _match_purchase, match_all_waiting, match_wording
from app.worker import _match_learned_wording
from tests.pricebook_helpers import make_location, make_product
from tests.resolution_helpers import make_receipt_purchase

SPREAD = "MOON SPREAD"


@pytest.fixture(autouse=True)
def _no_ranker():
    set_ranker(None)
    yield
    set_ranker(None)


@pytest.fixture
async def store(admin_client) -> dict:
    loc = await make_location(admin_client, "Harbor Grocer", "Harbor Grocer")
    spread = await make_product(admin_client, "Moon spread", "Moon spread jar")
    return {"loc": loc, "vendor": loc["vendor"]["id"], "spread": spread}


async def receipt(admin, loc: dict, *texts: str, day: int = 2) -> str:
    """A draft as the reader leaves it: every line read against what is learned now."""
    purchase_id = await make_receipt_purchase(
        admin.id,
        loc["id"],
        [{"raw_text": t, "line_total": "3.99", "qty": "1", "unit": "each"} for t in texts],
        purchased_at=datetime(2026, 5, day, 17, 30, tzinfo=UTC),
    )
    async with get_sessionmaker()() as db:
        await resolution.resolve_purchase(db, uuid.UUID(purchase_id))
    return purchase_id


async def commit(client, purchase_id: str) -> dict:
    r = await client.post(f"/api/v1/purchases/{purchase_id}/commit")
    assert r.status_code == 200, r.text
    return r.json()


async def lines(client, purchase_id: str) -> list[dict]:
    return (await client.get(f"/api/v1/purchases/{purchase_id}")).json()["lines"]


async def answer(client, purchase_id: str, **decision) -> dict:
    line = (await lines(client, purchase_id))[0]
    r = await client.post(
        f"/api/v1/purchases/{purchase_id}/lines/{line['id']}/resolve", json=decision
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_wording_learned_in_review_reaches_waiting_lines_at_its_commit(
    admin_client, admin, store
):
    old = await receipt(admin, store["loc"], SPREAD, f"{SPREAD} DARK", day=2)
    assert (await commit(admin_client, old))["also_matched"] == 0
    new = await receipt(admin, store["loc"], SPREAD, day=9)
    await answer(admin_client, new, product_id=store["spread"]["id"])
    # A draft's answer can still change, so it reaches nothing yet, the hourly look included.
    async with get_sessionmaker()() as db:
        assert await match_wording(db) == 0
    assert [ln["resolution"] for ln in await lines(admin_client, old)] == ["unmatched"] * 2

    assert (await commit(admin_client, new))["also_matched"] == 1
    matched, similar = await lines(admin_client, old)
    assert (matched["resolution"], matched["product"]["id"]) == ("alias", store["spread"]["id"])
    obs = (await admin_client.get(f"/api/v1/price-observations/{matched['observation_id']}")).json()
    assert (Decimal(obs["price"]), obs["observed_at"][:10]) == (Decimal("3.99"), "2026-05-02")
    # Similar wording is never enough.
    assert (similar["resolution"], similar["observation_id"]) == ("unmatched", None)


async def test_a_draft_read_before_the_wording_was_learned_matches_at_its_own_commit(
    admin_client, admin, store
):
    first = await receipt(admin, store["loc"], SPREAD)
    second = await receipt(admin, store["loc"], SPREAD, day=9)
    await answer(admin_client, first, product_id=store["spread"]["id"])
    await commit(admin_client, first)
    done = await commit(admin_client, second)
    assert done["also_matched"] == 1
    assert done["lines"][0]["resolution"] == "alias" and done["lines"][0]["observation_id"]
    assert (await admin_client.get("/api/v1/to-identify")).json()["items"] == []


@pytest.mark.parametrize(
    ("decision", "resolution_"),
    [({"ignore": True}, "ignored"), ({"supply_category": "wraps"}, "supply")],
)
async def test_a_learned_ignore_or_supply_reaches_them_without_a_price(
    admin_client, admin, store, decision, resolution_
):
    old = await receipt(admin, store["loc"], SPREAD)
    await commit(admin_client, old)
    new = await receipt(admin, store["loc"], SPREAD, day=9)
    await answer(admin_client, new, **decision)
    assert (await commit(admin_client, new))["also_matched"] == 1
    [line] = await lines(admin_client, old)
    assert (line["resolution"], line["observation_id"]) == (resolution_, None)


async def test_another_vendors_line_and_a_line_a_person_decided_are_left_alone(
    admin_client, admin, store
):
    elsewhere = await make_location(admin_client, "Juniper Market", "Juniper Market")
    other = await receipt(admin, elsewhere, SPREAD)
    await commit(admin_client, other)
    jam = await make_product(admin_client, "Moon jam", "Moon jam jar")
    decided = await receipt(admin, store["loc"], SPREAD)
    await answer(admin_client, decided, product_id=jam["id"])
    await commit(admin_client, decided)
    new = await receipt(admin, store["loc"], SPREAD, day=9)
    await answer(admin_client, new, product_id=store["spread"]["id"])
    assert (await commit(admin_client, new))["also_matched"] == 0
    assert (await lines(admin_client, other))[0]["resolution"] == "unmatched"
    assert (await lines(admin_client, decided))[0]["product"]["id"] == jam["id"]


async def test_lines_left_by_just_this_line_wait_for_their_own_answer(admin_client, admin, store):
    old = await receipt(admin, store["loc"], SPREAD, SPREAD)
    await commit(admin_client, old)
    one, _ = await lines(admin_client, old)
    body = {
        "vendor_id": store["vendor"],
        "raw_text_norm": SPREAD,
        "product_id": store["spread"]["id"],
    }
    r = await admin_client.post("/api/v1/to-identify/apply", json=body | {"line_ids": [one["id"]]})
    assert r.json()["applied"] == 1
    async with get_sessionmaker()() as db:
        assert await match_wording(db) == 0
    [group] = (await admin_client.get("/api/v1/to-identify")).json()["items"]
    assert group["line_count"] == 1
    # The rest answered by hand, nothing about them is special any more.
    assert (await admin_client.post("/api/v1/to-identify/apply", json=body)).json()["applied"] == 1
    assert all("left_waiting" not in ln["flags"] for ln in await lines(admin_client, old))


async def test_a_line_left_waiting_after_the_sweep_listed_it_is_not_matched(
    admin_client, admin, store, owner_conn
):
    old = await receipt(admin, store["loc"], SPREAD)
    await commit(admin_client, old)
    learned = await receipt(admin, store["loc"], "MOON SPRD", day=9)
    await answer(admin_client, learned, product_id=store["spread"]["id"])
    await commit(admin_client, learned)
    await owner_conn.execute(
        "UPDATE receipt_alias SET raw_text_norm = $1 WHERE raw_text_norm = 'MOON SPRD'", SPREAD
    )
    alias = await owner_conn.fetchval("SELECT id FROM receipt_alias")
    await owner_conn.execute(
        "UPDATE purchase_line SET flags = '{left_waiting}' WHERE purchase_id = $1", uuid.UUID(old)
    )
    listed = {uuid.UUID((await lines(admin_client, old))[0]["id"]): alias}
    async with get_sessionmaker()() as db:
        assert await _match_purchase(db, None, uuid.UUID(old), listed) == 0
    assert (await lines(admin_client, old))[0]["resolution"] == "unmatched"


async def test_the_worker_and_the_command_catch_wording_a_migration_re_keyed(
    admin_client, admin, store, owner_conn
):
    old = await receipt(admin, store["loc"], SPREAD)
    await commit(admin_client, old)
    learned = await receipt(admin, store["loc"], "MOON SPRD", day=9)
    await answer(admin_client, learned, product_id=store["spread"]["id"])
    assert (await commit(admin_client, learned))["also_matched"] == 0
    # As a normalizer migration does: the learned wording now has the waiting line's key.
    rekey = "UPDATE receipt_alias SET raw_text_norm = $1 WHERE raw_text_norm = 'MOON SPRD'"
    await owner_conn.execute(rekey, SPREAD)
    await _match_learned_wording(get_sessionmaker())
    [line] = await lines(admin_client, old)
    assert line["resolution"] == "alias" and line["observation_id"]
    async with get_sessionmaker()() as db:
        assert (await match_all_waiting(db, admin))[0] == 0  # nothing left, and no repeat


async def test_a_reopened_purchase_is_not_committed_behind_the_reviewer(admin_client, admin, store):
    old = await receipt(admin, store["loc"], SPREAD)
    await commit(admin_client, old)
    assert (await admin_client.post(f"/api/v1/purchases/{old}/reopen")).status_code == 200
    new = await receipt(admin, store["loc"], SPREAD, day=9)
    await answer(admin_client, new, product_id=store["spread"]["id"])
    assert (await commit(admin_client, new))["also_matched"] == 0
    body = (await admin_client.get(f"/api/v1/purchases/{old}")).json()
    assert (body["status"], body["lines"][0]["resolution"]) == ("reviewed", "unmatched")
