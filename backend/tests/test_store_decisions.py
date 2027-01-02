"""Deciding a new store a phone reported (docs/spec/19, 6D): the page's server side."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import asyncpg
import pytest

from app.core.db import get_sessionmaker
from app.services import store_decisions
from tests import test_store_filling as tf
from tests.geo_helpers import HOME_A, make_location, make_vendor
from tests.test_store_filling import HEADER, TEXT, Reader, fill, north, proposal

clean_geo = tf.clean_geo
no_map = tf.no_map
phone = tf.phone
reader = tf.reader
receipts_dir = tf.receipts_dir
recorded = tf.recorded

pytestmark = pytest.mark.usefixtures("receipts_dir")
__all__ = ["clean_geo", "no_map", "phone", "pytestmark", "reader", "receipts_dir", "recorded"]

URL = "/api/v1/store-proposals"
FORM = {
    "vendor_name": "Quillfish Grocer",
    "kind": "independent",
    "location_name": "Saltmarsh",
    "lat": HOME_A[0],
    "lon": HOME_A[1],
    "address": "Berth 12, Saltmarsh",
    "phone": "(555) 555-0188",
    "store_number": "0588",
}


async def listed(client: Any) -> list[dict[str, Any]]:
    r = await client.get(URL)
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def settle() -> bool:
    async with get_sessionmaker()() as db:
        return await store_decisions.settle_once(db)


async def draft(conn: asyncpg.Connection, body: dict[str, Any], store: str | None = None) -> str:
    """The draft the lines stage would have written for this receipt."""
    made = await conn.fetchval(
        "INSERT INTO purchase (id, vendor_location_id, receipt_document_id, purchased_at, total,"
        " status, source, entered_by) SELECT gen_random_uuid(), $2, d.id, now(), 4, 'draft',"
        " 'receipt', d.uploaded_by FROM receipt_document d WHERE d.id = $1 RETURNING id",
        uuid.UUID(body["document"]["id"]),
        None if store is None else uuid.UUID(store),
    )
    await conn.execute(
        "UPDATE ingest_job SET purchase_id = $1, status = 'needs_review' WHERE id = $2",
        made,
        uuid.UUID(body["job"]["id"]),
    )
    return str(made)


async def stores_of(conn: asyncpg.Connection, *purchases: str) -> list[str | None]:
    found = {
        str(r["id"]): r["vendor_location_id"]
        for r in await conn.fetch("SELECT id, vendor_location_id FROM purchase")
    }
    return [None if found[p] is None else str(found[p]) for p in purchases]


async def counts(conn: asyncpg.Connection) -> tuple[int, int, int]:
    return tuple(  # type: ignore[return-value]
        [
            await conn.fetchval(f"SELECT count(*) FROM {t}")
            for t in ("vendor", "vendor_location", "place")
        ]
    )


@pytest.fixture
async def waiting(reader: Reader, owner_conn: asyncpg.Connection) -> dict[str, Any]:
    """One new store with two receipts read and a third still waiting."""
    first = await reader.read("one")
    second = await reader.read("two")
    await fill()
    third = await reader.send("three")
    drafts = [await draft(owner_conn, first), await draft(owner_conn, second)]
    return {"id": str((await proposal()).id), "drafts": drafts, "unread": third}


# --- the list and the inbox -------------------------------------------------------------------


async def test_the_list_gives_each_value_with_its_source(admin_client, waiting):
    (item,) = await listed(admin_client)
    assert item["id"] == waiting["id"]
    assert item["fields"]["name"] == {"value": "QUILLFISH GROCER", "source": "receipt"}
    assert item["fields"]["kind"] == {"value": "independent", "source": "default"}
    assert item["pin"] == {"lat": HOME_A[0], "lon": HOME_A[1], "source": "phone"}
    assert item["vendor"] is None and item["location"] is None
    assert [r["purchase_id"] for r in item["receipts"]] == [*waiting["drafts"], None]


async def test_the_inbox_has_one_row_until_they_are_decided(admin_client, waiting):
    rows = (await admin_client.get("/api/v1/inbox")).json()["items"]
    (row,) = [r for r in rows if r["kind"] == "new_stores"]
    assert row["title"] == "1 new store to add"
    assert row["action_route"] == "/catalog/vendors/new-stores"
    assert (await admin_client.post(f"{URL}/{waiting['id']}/dismiss")).status_code == 204
    rows = (await admin_client.get("/api/v1/inbox")).json()["items"]
    assert "new_stores" not in [r["kind"] for r in rows]


async def test_it_says_which_stores_it_may_already_be(admin_client, reader: Reader):
    vendor = await make_vendor(admin_client, "Quillfish")
    near = await make_location(admin_client, "Quay", north(100), vendor_id=vendor["id"])
    await reader.read("like")
    await fill()
    (item,) = await listed(admin_client)
    assert item["vendor"] == {"id": vendor["id"], "name": "Quillfish"}
    assert item["location"] == {
        "id": near["id"],
        "vendor_name": "Quillfish",
        "location_name": "Quay",
    }


async def test_a_phone_cannot_read_or_decide(phone, waiting):
    assert (await phone.get(URL)).status_code == 403
    for action in ("accept", "match", "dismiss"):
        assert (await phone.post(f"{URL}/{waiting['id']}/{action}", json={})).status_code == 403


# --- 6D.3, 6D.8, 6D.13: add store -------------------------------------------------------------


async def test_one_accept_adds_the_store_and_files_its_receipts(
    admin_client, waiting, owner_conn: asyncpg.Connection, reader: Reader
):
    r = await admin_client.post(f"{URL}/{waiting['id']}/accept", json=FORM)
    assert r.status_code == 200, r.text
    made = r.json()
    assert (made["vendor_name"], made["location_name"]) == ("Quillfish Grocer", "Saltmarsh")
    assert await counts(owner_conn) == (1, 1, 1)
    location = (await admin_client.get(f"/api/v1/vendor-locations/{made['location_id']}")).json()
    assert location["receipt_identifiers"] == ["0588"] and location["publishable"] is False
    assert await stores_of(owner_conn, *waiting["drafts"]) == [made["location_id"]] * 2
    row = await proposal()
    assert row.status == "accepted" and row.decided_by is not None
    assert (row.lat, row.lon, row.accuracy_m) == (None, None, None)
    assert await listed(admin_client) == []
    # The next receipt from that store finds it by its number, sent from anywhere.
    later = await tf.tc.sent(admin_client, "next", ocr_text=TEXT)
    reader.recorded({"header": HEADER})
    await tf.ih.run_job(later["job"]["id"])
    header = (await tf.ih.stage_outputs(admin_client, later["job"]["id"]))["header"]
    assert header["location"]["vendor_location_id"] == made["location_id"]


async def test_a_draft_written_after_the_decision_gets_the_store(
    admin_client, reader: Reader, owner_conn: asyncpg.Connection
):
    body = await reader.read("slow")  # its header is read; its lines are not
    await fill()
    made = await admin_client.post(f"{URL}/{(await proposal()).id}/accept", json=FORM)
    late = await draft(owner_conn, body)
    assert await settle() is True
    assert await stores_of(owner_conn, late) == [made.json()["location_id"]]
    assert await settle() is False


async def test_a_store_chosen_by_hand_is_left_alone(
    admin_client, waiting, owner_conn: asyncpg.Connection
):
    vendor = await make_vendor(admin_client, "Gullwing Books")
    other = await make_location(admin_client, "Dock", north(5000), vendor_id=vendor["id"])
    chosen = await admin_client.patch(
        f"/api/v1/purchases/{waiting['drafts'][0]}", json={"vendor_location_id": other["id"]}
    )
    assert chosen.status_code == 200, chosen.text
    made = await admin_client.post(f"{URL}/{waiting['id']}/accept", json=FORM)
    assert await stores_of(owner_conn, *waiting["drafts"]) == [
        other["id"],
        made.json()["location_id"],
    ]


async def test_a_failure_part_way_adds_nothing(
    admin_client, waiting, owner_conn: asyncpg.Connection
):
    for change, code in (
        ({"phone": "no digits"}, "invalid_phone"),
        ({"opening_hours": "whenever"}, "invalid_opening_hours"),
    ):
        r = await admin_client.post(f"{URL}/{waiting['id']}/accept", json={**FORM, **change})
        assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert await counts(owner_conn) == (0, 0, 0)
    assert (await proposal()).status == "ready"
    assert len(await listed(admin_client)) == 1


async def test_a_new_branch_joins_its_vendor(admin_client, waiting, owner_conn):
    vendor = await make_vendor(admin_client, "Quillfish")
    form = {**FORM, "vendor_id": vendor["id"]}
    both = await admin_client.post(f"{URL}/{waiting['id']}/accept", json=form)
    assert both.status_code == 422
    form.pop("vendor_name")
    made = await admin_client.post(f"{URL}/{waiting['id']}/accept", json=form)
    assert made.status_code == 200 and made.json()["vendor_id"] == vendor["id"]
    assert await counts(owner_conn) == (1, 1, 1)


async def test_a_name_already_taken_makes_no_second_vendor(admin_client, waiting, owner_conn):
    vendor = await make_vendor(admin_client, "QUILLFISH grocer")
    made = await admin_client.post(f"{URL}/{waiting['id']}/accept", json=FORM)
    assert made.status_code == 200 and made.json()["vendor_id"] == vendor["id"]


async def test_a_deactivated_vendor_is_not_brought_back_quietly(admin_client, waiting, owner_conn):
    vendor = await make_vendor(admin_client, "Quillfish Grocer")
    await admin_client.post(f"/api/v1/vendors/{vendor['id']}/deactivate")
    r = await admin_client.post(f"{URL}/{waiting['id']}/accept", json=FORM)
    assert r.status_code == 409 and r.json()["error"]["code"] == "vendor_inactive"
    assert await counts(owner_conn) == (1, 0, 0)


# --- this is a store we have, and not a store -------------------------------------------------


async def test_this_is_that_store_files_them_and_adds_nothing(
    admin_client, waiting, owner_conn: asyncpg.Connection
):
    vendor = await make_vendor(admin_client, "Quillfish")
    quay = await make_location(admin_client, "Quay", north(100), vendor_id=vendor["id"])
    before = await counts(owner_conn)
    r = await admin_client.post(
        f"{URL}/{waiting['id']}/match", json={"vendor_location_id": quay["id"]}
    )
    assert r.status_code == 200 and r.json()["location_id"] == quay["id"]
    assert await counts(owner_conn) == before
    assert await stores_of(owner_conn, *waiting["drafts"]) == [quay["id"]] * 2
    assert (await proposal()).status == "matched"


async def test_a_closed_store_cannot_be_the_one(admin_client, waiting):
    vendor = await make_vendor(admin_client, "Quillfish")
    quay = await make_location(admin_client, "Quay", north(100), vendor_id=vendor["id"])
    await admin_client.post(f"/api/v1/vendor-locations/{quay['id']}/deactivate")
    for location in (quay["id"], str(uuid.uuid4())):
        r = await admin_client.post(
            f"{URL}/{waiting['id']}/match", json={"vendor_location_id": location}
        )
        assert r.status_code == 404
    assert (await proposal()).status == "ready"


async def test_not_a_store_leaves_the_receipts_without_one(
    admin_client, waiting, owner_conn: asyncpg.Connection
):
    assert (await admin_client.post(f"{URL}/{waiting['id']}/dismiss")).status_code == 204
    assert await counts(owner_conn) == (0, 0, 0)
    assert await stores_of(owner_conn, *waiting["drafts"]) == [None, None]
    row = await proposal()
    assert row.status == "dismissed" and row.lat is None


async def test_a_decision_is_made_once(admin_client, waiting, owner_conn: asyncpg.Connection):
    answers = await asyncio.gather(
        *(admin_client.post(f"{URL}/{waiting['id']}/accept", json=FORM) for _ in range(2))
    )
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert await counts(owner_conn) == (1, 1, 1)
    again = await admin_client.post(f"{URL}/{waiting['id']}/dismiss")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"
    missing = await admin_client.post(f"{URL}/{uuid.uuid4()}/dismiss")
    assert missing.status_code == 404


# --- closing by itself ------------------------------------------------------------------------


@pytest.mark.parametrize("same", [True, False])
async def test_it_closes_once_every_receipt_has_a_store(
    admin_client, reader: Reader, owner_conn: asyncpg.Connection, same: bool
):
    vendor = await make_vendor(admin_client, "Gullwing Books")
    one = await make_location(admin_client, "Dock", north(5000), vendor_id=vendor["id"])
    two = await make_location(admin_client, "Pier", north(7000), vendor_id=vendor["id"])
    bodies = [await reader.read("a"), await reader.read("b")]
    await fill()
    await draft(owner_conn, bodies[0], one["id"])
    assert await settle() is False and len(await listed(admin_client)) == 1
    await draft(owner_conn, bodies[1], one["id"] if same else two["id"])
    assert await listed(admin_client) == []  # at once, before the worker closes it
    assert await settle() is True
    row = await proposal()
    assert (row.status, row.decided_by, row.lat) == (
        "matched" if same else "dismissed",
        None,
        None,
    )
    assert row.vendor_location_id == (uuid.UUID(one["id"]) if same else None)


async def test_it_closes_when_its_only_receipt_is_removed(
    admin_client, reader: Reader, owner_conn: asyncpg.Connection
):
    await reader.read("gone")
    await fill()
    await owner_conn.execute("UPDATE ingest_job SET status = 'discarded'")
    assert await settle() is True
    assert (await proposal()).status == "dismissed"


# --- back to the phone ------------------------------------------------------------------------


async def test_the_phone_learns_what_became_of_its_new_stores(
    admin_client, phone, waiting, owner_conn: asyncpg.Connection
):
    url = "/api/v1/capture/stores"
    before = await phone.get(url)
    assert before.json()["decided"] == []
    made = (await admin_client.post(f"{URL}/{waiting['id']}/accept", json=FORM)).json()
    after = await phone.get(url, headers={"If-None-Match": before.headers["ETag"]})
    assert after.status_code == 200
    assert after.json()["decided"] == [
        {
            "new_store_id": str((await proposal()).client_id),
            "outcome": "accepted",
            "vendor_location_id": made["location_id"],
        }
    ]
    assert made["location_id"] in [s["id"] for s in after.json()["items"]]
    same = await phone.get(url, headers={"If-None-Match": after.headers["ETag"]})
    assert same.status_code == 304


async def test_a_dismissed_store_names_no_location_and_is_told_to_its_own_user_only(
    admin_client, phone, waiting, owner_conn: asyncpg.Connection
):
    await admin_client.post(f"{URL}/{waiting['id']}/dismiss")
    (told,) = (await phone.get("/api/v1/capture/stores")).json()["decided"]
    assert (told["outcome"], told["vendor_location_id"]) == ("dismissed", None)
    other = await owner_conn.fetchval(
        "INSERT INTO app_user (id, email, display_name, password_hash, role)"
        " VALUES (gen_random_uuid(), 'other@example.com', 'Other', 'x', 'member') RETURNING id"
    )
    await owner_conn.execute("UPDATE store_proposal SET user_id = $1", other)
    assert (await phone.get("/api/v1/capture/stores")).json()["decided"] == []
