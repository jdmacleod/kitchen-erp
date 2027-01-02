"""New stores reported from a phone (docs/spec/19, 6D): receiving them."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import asyncpg
import httpx
import pytest

from app.services.store_proposals import clean_name
from tests import geo_helpers as gh
from tests import ingest_helpers as ih
from tests import test_capture as tc
from tests.conftest import run_alembic
from tests.geo_helpers import HOME_A, HOME_B
from tests.ingest_helpers import png_bytes, upload
from tests.test_capture import match, sent, two_stores

clean_geo = gh.clean_geo
receipts_dir = ih.receipts_dir
phone = tc.phone
__all__ = ["clean_geo", "phone", "pytestmark", "receipts_dir"]

pytestmark = pytest.mark.usefixtures("receipts_dir")


def new(client_id: str, **more: str) -> dict[str, str]:
    return {"new_store_id": client_id, **more}


async def proposals(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch("SELECT * FROM store_proposal ORDER BY created_at")
    return [dict(r) for r in rows]


async def document(conn: asyncpg.Connection, body: dict[str, Any]) -> dict[str, Any]:
    row = await conn.fetchrow(
        "SELECT store_proposal_id, capture_location_id, capture_location_source,"
        " capture_geo IS NOT NULL AS has_geo FROM receipt_document WHERE id = $1",
        uuid.UUID(body["document"]["id"]),
    )
    return dict(row)


async def decide(conn: asyncpg.Connection, status: str, location: str | None) -> None:
    await conn.execute(
        "UPDATE store_proposal SET status = $1, vendor_location_id = $2, decided_at = now(),"
        " lat = NULL, lon = NULL, accuracy_m = NULL",
        status,
        None if location is None else uuid.UUID(location),
    )


async def test_a_new_store_makes_a_proposal_and_nothing_else(
    admin_client: httpx.AsyncClient, phone, owner_conn: asyncpg.Connection
):
    client_id = str(uuid.uuid4())
    form = new(client_id, new_store_name="  Quillfish\nGrocer ", accuracy_m="12.5")
    body = await sent(phone, "first", lat=HOME_A[0], lon=HOME_A[1], form=form)
    assert body["store_hint"] == "kept" and body["document"]["has_capture_geo"] is False
    (made,) = await proposals(owner_conn)
    assert str(made["client_id"]) == client_id
    assert (made["status"], made["name"]) == ("waiting", "Quillfish Grocer")
    assert (str(made["lat"]), str(made["lon"]), str(made["accuracy_m"])) == (*HOME_A, "12.5")
    assert await document(owner_conn, body) == {
        "store_proposal_id": made["id"],
        "capture_location_id": None,
        "capture_location_source": None,
        "has_geo": False,
    }
    for table in ("vendor", "vendor_location", "place"):
        assert await owner_conn.fetchval(f"SELECT count(*) FROM {table}") == 0


async def test_the_position_does_not_count_as_nearness(admin_client, phone, db_session):
    await two_stores(admin_client)
    at = {"lat": HOME_A[0], "lon": HOME_A[1]}
    plain = await sent(phone, "plain", **at)
    reported = await sent(phone, "reported", form=new(str(uuid.uuid4())), **at)
    assert (await match(db_session, plain["document"]["id"]))["candidates"]
    assert not (await match(db_session, reported["document"]["id"]))["candidates"]


async def test_no_fix_and_no_name_is_still_a_new_store(phone, owner_conn: asyncpg.Connection):
    body = await sent(phone, "bare", form=new(str(uuid.uuid4())))
    (made,) = await proposals(owner_conn)
    assert (made["name"], made["lat"], made["accuracy_m"]) == (None, None, None)
    assert (await document(owner_conn, body))["store_proposal_id"] == made["id"]


# --- 6D.4: one store, one proposal ------------------------------------------------------------


async def test_three_receipts_and_their_retries_make_one_proposal(
    phone, owner_conn: asyncpg.Connection
):
    client_id = str(uuid.uuid4())
    await sent(phone, "one", form=new(client_id))
    at = {"lat": HOME_A[0], "lon": HOME_A[1]}
    named = new(client_id, new_store_name="Quillfish", accuracy_m="30")
    await sent(phone, "two", form=named, **at)
    elsewhere = {"lat": HOME_B[0], "lon": HOME_B[1]}
    other = new(client_id, new_store_name="Another", accuracy_m="5")
    await sent(phone, "three", form=other, **elsewhere)
    await owner_conn.execute("DELETE FROM idempotency_key")
    for seed in ("one", "two", "three"):
        again = await upload(phone, png_bytes(seed), form=other, **elsewhere)
        assert again.status_code == 200, again.text
    (made,) = await proposals(owner_conn)
    # A later receipt fills in what was missing and changes nothing else.
    assert (made["name"], str(made["lat"]), str(made["accuracy_m"])) == (
        "Quillfish",
        HOME_A[0],
        "30",
    )
    linked = "SELECT count(*) FROM receipt_document WHERE store_proposal_id = $1"
    assert await owner_conn.fetchval(linked, made["id"]) == 3


async def test_two_receipts_at_once_make_one_proposal(phone, owner_conn: asyncpg.Connection):
    form = new(str(uuid.uuid4()), new_store_name="Quillfish")
    await asyncio.gather(*(sent(phone, f"race-{n}", form=form) for n in range(3)))
    assert len(await proposals(owner_conn)) == 1


async def test_a_file_already_here_makes_no_proposal(phone, owner_conn: asyncpg.Connection):
    body = await sent(phone, "seen")
    again = await upload(phone, png_bytes("seen"), form=new(str(uuid.uuid4())))
    assert again.status_code == 200, again.text
    assert await proposals(owner_conn) == []
    assert (await document(owner_conn, body))["store_proposal_id"] is None


async def test_another_persons_phone_has_its_own_proposal(
    phone, owner_conn: asyncpg.Connection, admin_client
):
    client_id = str(uuid.uuid4())
    await sent(phone, "mine", form=new(client_id))
    other = await owner_conn.fetchval(
        "INSERT INTO app_user (id, email, display_name, password_hash, role, active)"
        " VALUES (gen_random_uuid(), 'second@example.com', 'Second', 'x', 'member', true)"
        " RETURNING id"
    )
    await owner_conn.execute("UPDATE store_proposal SET user_id = $1", other)
    await sent(phone, "theirs", form=new(client_id))
    assert len(await proposals(owner_conn)) == 2


# --- 6D.15: a receipt that arrives after the decision -----------------------------------------


@pytest.mark.parametrize("outcome", ["accepted", "matched"])
async def test_a_late_receipt_goes_to_the_store_it_turned_out_to_be(
    admin_client, phone, db_session, owner_conn: asyncpg.Connection, outcome: str
):
    lark, _ = await two_stores(admin_client)
    form = new(str(uuid.uuid4()), new_store_name="Lark")
    await sent(phone, "early", form=form)
    await decide(owner_conn, outcome, lark)
    body = await sent(phone, "late", lat=HOME_B[0], lon=HOME_B[1], form=form)
    row = await document(owner_conn, body)
    assert (str(row["capture_location_id"]), row["capture_location_source"]) == (lark, "person")
    (made,) = await proposals(owner_conn)
    assert made["status"] == outcome and made["lat"] is None
    found = await match(db_session, body["document"]["id"])
    assert found["matched"] is True and found["vendor_location_id"] == lark


async def test_a_late_receipt_of_a_dismissed_or_closed_store_has_none(
    admin_client, phone, owner_conn: asyncpg.Connection
):
    lark, _ = await two_stores(admin_client)
    form = new(str(uuid.uuid4()))
    await sent(phone, "early", form=form)
    await decide(owner_conn, "dismissed", None)
    dismissed = await sent(phone, "dismissed", lat=HOME_A[0], lon=HOME_A[1], form=form)
    await decide(owner_conn, "accepted", lark)
    closed = await admin_client.post(f"/api/v1/vendor-locations/{lark}/deactivate")
    assert closed.status_code == 200, closed.text
    after = await sent(phone, "closed", form=form)
    for body in (dismissed, after):
        row = await document(owner_conn, body)
        assert (row["capture_location_id"], row["has_geo"]) == (None, False)
    (made,) = await proposals(owner_conn)
    assert made["status"] == "accepted" and made["lat"] is None


async def test_a_removed_receipt_sent_again_takes_the_new_store(
    admin_client, phone, owner_conn: asyncpg.Connection
):
    lark, _ = await two_stores(admin_client)
    body = await sent(phone, "back", store=(lark, "nearby"), lat=HOME_A[0], lon=HOME_A[1])
    await owner_conn.execute("UPDATE ingest_job SET status = 'discarded'")
    again = await upload(phone, png_bytes("back"), form=new(str(uuid.uuid4())))
    assert again.status_code == 200 and again.json()["revived"] is True
    (made,) = await proposals(owner_conn)
    row = await document(owner_conn, body)
    assert (row["store_proposal_id"], row["capture_location_id"]) == (made["id"], None)
    assert row["has_geo"] is False


# --- what is refused, and what is not ---------------------------------------------------------


async def test_fields_that_do_not_go_together_are_refused(phone, owner_conn: asyncpg.Connection):
    some = str(uuid.uuid4())
    at = {"lat": HOME_A[0], "lon": HOME_A[1]}
    for form in (
        {**new(some), "store_id": some, "store_source": "person"},
        {"new_store_name": "Quillfish"},
        {**at, "accuracy_m": "5"},
        new(some, accuracy_m="5"),
        new(some, accuracy_m="-1", **at),
        new(some, accuracy_m="NaN", **at),
        new(some, lat="NaN", lon="NaN"),
        new(some, lat=HOME_A[0]),
        new(some, lat="91", lon="0"),
        new("not-an-id"),
    ):
        r = await upload(phone, png_bytes("refused"), form=form)
        assert r.status_code == 422, (form, r.text)
    assert await proposals(owner_conn) == []


async def test_the_new_store_is_part_of_the_idempotent_request(phone):
    key = {"Idempotency-Key": "scan-new"}
    form = new(str(uuid.uuid4()))
    first = await upload(phone, png_bytes("key"), form=form, headers=key)
    again = await upload(phone, png_bytes("key"), form=form, headers=key)
    assert again.headers["Idempotent-Replayed"] == "true" and again.json() == first.json()
    other = await upload(phone, png_bytes("key"), form=new(str(uuid.uuid4())), headers=key)
    assert other.json()["error"]["code"] == "idempotency_key_reused"


def test_an_odd_name_is_tidied_not_refused():
    assert clean_name(" Quill\x00fish \n\t Grocer ") == "Quill fish Grocer"
    assert clean_name("x" * 500) == "x" * 200
    assert clean_name("\x00 \n") is None and clean_name(None) is None


# --- the table --------------------------------------------------------------------------------


async def test_a_decided_proposal_cannot_keep_the_position(phone, owner_conn: asyncpg.Connection):
    at = {"lat": HOME_A[0], "lon": HOME_A[1]}
    await sent(phone, "erase", form=new(str(uuid.uuid4())), **at)
    with pytest.raises(asyncpg.CheckViolationError):
        await owner_conn.execute(
            "UPDATE store_proposal SET status = 'dismissed', decided_at = now()"
        )


async def test_migration_0080_goes_down_and_up(owner_conn: asyncpg.Connection):
    from app.core.db import dispose_engine

    there = "SELECT to_regclass('store_proposal') IS NOT NULL"
    run_alembic("downgrade", "0079")
    await dispose_engine()
    try:
        assert await owner_conn.fetchval(there) is False
    finally:
        run_alembic("upgrade", "head")
        await dispose_engine()
    assert await owner_conn.fetchval(there) is True
