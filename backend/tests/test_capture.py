"""The server's side of the receipt capture app (docs/spec/19, criteria 6A.1-6A.10).
Invented stores on the synthetic grid."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest

from app.core.config import get_settings
from app.ingest import header
from app.main import app
from tests import geo_helpers as gh
from tests import ingest_helpers as ih
from tests.conftest import run_alembic
from tests.geo_helpers import HOME_A, HOME_B, MID, make_location, make_vendor
from tests.ingest_helpers import png_bytes, upload

clean_geo = gh.clean_geo
receipts_dir = ih.receipts_dir
__all__ = ["clean_geo", "receipts_dir"]

SCANNED = datetime(2026, 12, 27, 18, 5, tzinfo=UTC)
NONCE = "a-nonce-the-phone-made"


@pytest.fixture
async def phone(admin_client: httpx.AsyncClient) -> AsyncIterator[httpx.AsyncClient]:
    """A client holding only a receipts:capture token; its id and token are on it."""
    made = await admin_client.post(
        "/api/v1/api-tokens", json={"name": "phone", "scopes": ["receipts:capture"]}
    )
    assert made.status_code == 201, made.text
    plaintext = made.json()["plaintext"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {plaintext}"},
    ) as client:
        client.token_id = made.json()["token"]["id"]  # type: ignore[attr-defined]
        client.plaintext = plaintext  # type: ignore[attr-defined]
        yield client


async def two_stores(client: httpx.AsyncClient) -> tuple[str, str]:
    """Two vendors' stores, each with its own printed store number."""
    ids = []
    for name, at, number in (
        ("Larkspur Market", HOME_A, "0412"),
        ("Gullwing Grocer", HOME_B, "0733"),
    ):
        vendor = await make_vendor(client, name)
        made = await make_location(
            client, f"{name} Main", at, vendor_id=vendor["id"], receipt_identifiers=[number]
        )
        ids.append(made["id"])
    return ids[0], ids[1]


async def match(db_session, document_id: str, **kw: Any) -> dict[str, Any]:
    found = await header.match_location(
        db_session,
        document_id=uuid.UUID(document_id),
        receipt_text=kw.pop("receipt_text", "KELP 1.00"),
        merchant_name=kw.pop("merchant_name", None),
        store_identifier=kw.pop("store_identifier", None),
        **kw,
    )
    return found.as_json()


async def sent(client: httpx.AsyncClient, seed: str, **kw: Any) -> dict[str, Any]:
    r = await upload(client, png_bytes(seed), **kw)
    assert r.status_code == 201, r.text
    return r.json()


# --- 6A.1, 6A.2: what the phone may do, and the store list ------------------------------------


async def test_a_capture_token_uploads_and_reads_stores_only(phone, receipts_dir: Path):
    body = await sent(phone, "scoped")
    assert (await phone.get("/api/v1/capture/stores")).status_code == 200
    for path in (f"/api/v1/receipts/{body['document']['id']}", "/api/v1/purchases"):
        refused = await phone.get(path)
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "insufficient_scope"


async def test_the_store_list_holds_active_stores_and_only_the_named_fields(
    admin_client: httpx.AsyncClient, phone
):
    lark, gull = await two_stores(admin_client)
    stall = await make_location(
        admin_client,
        "Plum Stall",
        MID,
        vendor={"name": "Plum Stand", "kind": "independent"},
        parent_location_id=lark,
    )
    closed = await admin_client.post(f"/api/v1/vendor-locations/{gull}/deactivate")
    assert closed.status_code == 200, closed.text
    items = (await phone.get("/api/v1/capture/stores")).json()["items"]
    assert [i["id"] for i in items] == [lark, stall["id"]]
    assert set(items[0]) == {
        "id",
        "vendor_name",
        "location_name",
        "lat",
        "lon",
        "parent_location_id",
    }
    assert items[0]["vendor_name"] == "Larkspur Market"
    assert isinstance(items[0]["lat"], str) and isinstance(items[0]["lon"], str)
    assert items[1]["parent_location_id"] == lark


async def test_an_unchanged_store_list_answers_304(admin_client: httpx.AsyncClient, phone):
    lark, _ = await two_stores(admin_client)
    etag = (await phone.get("/api/v1/capture/stores")).headers["ETag"]
    for known in (etag, f'"other", W/{etag}'):
        same = await phone.get("/api/v1/capture/stores", headers={"If-None-Match": known})
        assert (same.status_code, same.content) == (304, b"")
        assert same.headers["ETag"] == etag
    renamed = await admin_client.patch(
        f"/api/v1/vendor-locations/{lark}", json={"name": "Larkspur Dock"}
    )
    assert renamed.status_code == 200, renamed.text
    changed = await phone.get("/api/v1/capture/stores", headers={"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["ETag"] != etag


# --- 6A.3, 6A.4: the hint in matching ---------------------------------------------------------


async def test_a_store_the_person_chose_settles_it(
    admin_client, phone, db_session, receipts_dir: Path
):
    lark, _ = await two_stores(admin_client)
    body = await sent(phone, "chosen", store=(lark, "person"))
    assert body["store_hint"] == "kept"
    # Even when the printed name looks like the other store's.
    found = await match(db_session, body["document"]["id"], merchant_name="Gullwing Grocer")
    assert found["matched"] is True and found["vendor_location_id"] == lark
    assert found["candidates"][0]["evidence"]["hint"] == "person"


async def test_another_stores_printed_number_leaves_it_for_review(
    admin_client, phone, db_session, receipts_dir: Path
):
    lark, gull = await two_stores(admin_client)
    document = (await sent(phone, "disagrees", store=(lark, "person")))["document"]["id"]
    found = await match(db_session, document, store_identifier="0733")
    assert found["matched"] is False and found["vendor_location_id"] is None
    assert {c["vendor_location_id"] for c in found["candidates"][:2]} == {lark, gull}
    # Its own number beside the other's settles it again.
    both = await match(
        db_session, document, store_identifier="0733", receipt_text="STORE 0412\nKELP 1.00"
    )
    assert both["matched"] is True and both["vendor_location_id"] == lark


async def test_another_stores_printed_phone_leaves_it_for_review(
    admin_client, phone, db_session, receipts_dir: Path
):
    lark, gull = await two_stores(admin_client)
    r = await admin_client.patch(f"/api/v1/vendor-locations/{gull}", json={"phone": "555-555-0142"})
    assert r.status_code == 200, r.text
    document = (await sent(phone, "phone", store=(lark, "person")))["document"]["id"]
    found = await match(db_session, document, phone_text="(555) 555-0142")
    assert found["matched"] is False
    assert {c["vendor_location_id"] for c in found["candidates"][:2]} == {lark, gull}


async def test_a_nearby_hint_weighs_what_proximity_does(
    admin_client, phone, db_session, receipts_dir: Path
):
    lark, gull = await two_stores(admin_client)
    hinted = (await sent(phone, "near", store=(lark, "nearby")))["document"]["id"]
    near = (await sent(phone, "geo", lat=HOME_A[0], lon=HOME_A[1]))["document"]["id"]
    by_hint = await match(db_session, hinted)
    by_place = await match(db_session, near)
    assert by_hint["matched"] is True and by_hint["vendor_location_id"] == lark
    assert by_hint["candidates"][0]["score"] == by_place["candidates"][0]["score"] == "0.700"
    # A printed store number outranks it.
    found = await match(db_session, hinted, store_identifier="0733")
    assert found["matched"] is True and found["vendor_location_id"] == gull


async def test_a_nearby_hint_and_proximity_count_once(
    admin_client, phone, db_session, receipts_dir: Path
):
    lark, _ = await two_stores(admin_client)
    body = await sent(phone, "twice", store=(lark, "nearby"), lat=HOME_A[0], lon=HOME_A[1])
    found = await match(db_session, body["document"]["id"])
    assert found["candidates"][0]["score"] == "0.700"


# --- 6A.5, 6A.6, 6A.7: the upload itself ------------------------------------------------------


async def test_an_unknown_or_closed_store_never_refuses_the_receipt(
    admin_client, phone, owner_conn: asyncpg.Connection, receipts_dir: Path
):
    lark, _ = await two_stores(admin_client)
    closed = await admin_client.post(f"/api/v1/vendor-locations/{lark}/deactivate")
    assert closed.status_code == 200, closed.text
    for seed, store in (("unknown", str(uuid.uuid4())), ("closed", lark)):
        body = await sent(phone, seed, store=(store, "person"))
        assert body["store_hint"] == "dropped"
        row = await owner_conn.fetchrow(
            "SELECT capture_location_id, capture_location_source FROM receipt_document"
            " WHERE id = $1",
            uuid.UUID(body["document"]["id"]),
        )
        assert tuple(row) == (None, None)


async def test_the_two_fields_come_together(phone, receipts_dir: Path):
    for form in ({"store_id": str(uuid.uuid4())}, {"store_source": "nearby"}):
        r = await phone.post(
            "/api/v1/receipts",
            files={"image": ("r.png", png_bytes("half"), "image/png")},
            data=form,
        )
        assert r.status_code == 422, r.text


async def test_without_the_fields_nothing_changes(admin_client, db_session, receipts_dir: Path):
    await two_stores(admin_client)
    body = await sent(admin_client, "plain")
    assert body["store_hint"] is None
    found = await match(db_session, body["document"]["id"], merchant_name="Larkspur Market")
    assert all("hint" not in c["evidence"] for c in found["candidates"])


async def test_the_hint_is_part_of_the_idempotent_request(admin_client, phone, receipts_dir: Path):
    lark, gull = await two_stores(admin_client)
    key = {"Idempotency-Key": "scan-1"}
    first = await upload(phone, png_bytes("key"), store=(lark, "nearby"), headers=key)
    again = await upload(phone, png_bytes("key"), store=(lark, "nearby"), headers=key)
    assert again.headers["Idempotent-Replayed"] == "true" and again.json() == first.json()
    other = await upload(phone, png_bytes("key"), store=(gull, "nearby"), headers=key)
    assert other.json()["error"]["code"] == "idempotency_key_reused"


async def test_the_same_bytes_later_make_nothing_new(
    admin_client, phone, owner_conn: asyncpg.Connection, receipts_dir: Path
):
    lark, _ = await two_stores(admin_client)
    key = {"Idempotency-Key": "scan-2"}
    first = await sent(phone, "late", store=(lark, "person"), headers=key)
    await owner_conn.execute("DELETE FROM idempotency_key")  # the window has passed
    late = await upload(phone, png_bytes("late"), store=(lark, "person"), headers=key)
    assert late.status_code == 200
    assert late.json()["document"]["id"] == first["document"]["id"]
    assert late.json()["store_hint"] == "kept"
    # Its store has closed since: the duplicate still holds it, and matching won't use it.
    await owner_conn.execute("DELETE FROM idempotency_key")
    closed = await admin_client.post(f"/api/v1/vendor-locations/{lark}/deactivate")
    assert closed.status_code == 200, closed.text
    after = await upload(phone, png_bytes("late"), store=(lark, "person"), headers=key)
    assert after.json()["store_hint"] == "dropped"
    assert await owner_conn.fetchval("SELECT count(*) FROM receipt_document") == 1
    assert await owner_conn.fetchval("SELECT count(*) FROM ingest_job") == 1


# --- 6A.8: proving the server -----------------------------------------------------------------


def expected_proof(plaintext: str, nonce: str) -> str:
    """Worked out as the phone does, from nothing but its token."""
    key = hashlib.sha256(plaintext.encode()).hexdigest()
    return hmac.new(key.encode(), nonce.encode(), hashlib.sha256).hexdigest()


async def hello(client: httpx.AsyncClient, token_id: str, nonce: str = NONCE) -> str:
    r = await client.post("/api/v1/capture/hello", json={"token_id": token_id, "nonce": nonce})
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"proof"}
    return r.json()["proof"]


async def test_hello_proves_only_a_live_token(admin_client, phone, client: httpx.AsyncClient):
    right = expected_proof(phone.plaintext, NONCE)
    assert await hello(client, phone.token_id) == right
    assert await hello(client, phone.token_id, NONCE + "2") != right

    unknown = str(uuid.uuid4())
    proof = await hello(client, unknown)
    # Same shape, and as steady as a live one's: asking twice tells nothing.
    assert len(proof) == len(right) and proof == await hello(client, unknown)

    gone = await admin_client.post(f"/api/v1/api-tokens/{phone.token_id}/revoke")
    assert gone.status_code == 200, gone.text
    assert await hello(client, phone.token_id) != right


async def test_hello_wants_a_real_nonce(client: httpx.AsyncClient):
    r = await client.post(
        "/api/v1/capture/hello", json={"token_id": str(uuid.uuid4()), "nonce": "short"}
    )
    assert r.status_code == 422


# --- connecting a phone ------------------------------------------------------------------------


def scan(code: list[str]) -> str:
    """Reads the drawn code back, as a phone's camera would."""
    import zxingcpp
    from PIL import Image

    size, scale, margin = len(code), 4, 4
    image = Image.new("L", (size + 2 * margin, size + 2 * margin), 255)
    for y, row in enumerate(code):
        for x, square in enumerate(row):
            if square == "1":
                image.putpixel((x + margin, y + margin), 0)
    [found] = zxingcpp.read_barcodes(image.resize((image.width * scale,) * 2, 0))
    return found.text


async def test_a_phone_connects_from_its_code_alone(
    admin_client, client: httpx.AsyncClient, owner_conn: asyncpg.Connection
):
    made = await admin_client.post(
        "/api/v1/capture/phones",
        json={"name": "hall phone", "address": "http://kitchen.local:8080/"},
        headers={"Idempotency-Key": "connect-1"},
    )
    assert made.status_code == 201, made.text
    assert made.headers["Cache-Control"] == "no-store"
    body = made.json()
    assert body["token"]["scopes"] == ["receipts:capture"]
    held = json.loads(scan(body["code"]))
    assert set(held) == {"v", "address", "token_id", "token"}
    assert held["address"] == "http://kitchen.local:8080" and held["v"] == 1
    assert await hello(client, held["token_id"]) == expected_proof(held["token"], NONCE)
    stores = await client.get(
        "/api/v1/capture/stores", headers={"Authorization": f"Bearer {held['token']}"}
    )
    assert stores.status_code == 200
    # The token is in the code and nowhere else: not in the answer, nor kept.
    assert held["token"] not in made.text
    assert await owner_conn.fetchval("SELECT count(*) FROM idempotency_key") == 0
    listed = (await admin_client.get("/api/v1/api-tokens")).json()["items"]
    assert [t["name"] for t in listed] == ["hall phone"]


async def test_a_phone_learns_every_address(
    admin_client, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    """#646. The one typed stays first, and a mistake in the setting reaches no phone."""
    known = "http://192.168.1.20:8080 http://kitchen.local:8080 kitchen http://localhost:8080"
    monkeypatch.setattr(get_settings(), "server_address", known)
    made = await admin_client.post(
        "/api/v1/capture/phones", json={"name": "phone", "address": "http://kitchen.local:8080"}
    )
    held = json.loads(scan(made.json()["code"]))
    assert held["address"] == "http://kitchen.local:8080"
    assert held["addresses"] == ["http://192.168.1.20:8080"]
    signed = {"Authorization": f"Bearer {held['token']}"}
    listed = await client.get("/api/v1/capture/stores", headers=signed)
    assert listed.json()["addresses"] == ["http://192.168.1.20:8080", "http://kitchen.local:8080"]
    # A new address is news, though no store changed.
    monkeypatch.setattr(get_settings(), "server_address", "http://192.168.1.33:8080")
    again = await client.get(
        "/api/v1/capture/stores", headers=signed | {"If-None-Match": listed.headers["ETag"]}
    )
    assert again.status_code == 200 and again.json()["addresses"] == ["http://192.168.1.33:8080"]


@pytest.mark.parametrize(
    "address",
    [
        "kitchen.local",
        "ftp://kitchen.local",
        "http://",
        "http://kitchen.local/app",
        "http://kitchen.local?a=1",
        "http://" + "me" + "@" + "kitchen.local",
        "http://kitchen.local:port",
    ],
)
async def test_an_address_is_only_a_server(admin_client, address: str):
    r = await admin_client.post(
        "/api/v1/capture/phones", json={"name": "phone", "address": address}
    )
    assert r.status_code == 422, r.text


@pytest.mark.parametrize(
    "host",
    ["localhost", "LOCALHOST", "app.localhost", "127.0.0.1", "[::1]", "0.0.0.0"],  # noqa: S104
)
async def test_a_phone_is_never_sent_to_itself(admin_client, host: str):
    r = await admin_client.post(
        "/api/v1/capture/phones", json={"name": "phone", "address": f"http://{host}:8080"}
    )
    assert r.status_code == 422, r.text
    assert "A phone can't reach this address" in r.text
    assert (await admin_client.get("/api/v1/api-tokens")).json()["items"] == []


async def test_a_capture_token_cannot_connect_another_phone(phone):
    r = await phone.post(
        "/api/v1/capture/phones", json={"name": "second", "address": "http://kitchen.local"}
    )
    assert r.status_code == 403


# --- 6A.9, 6A.10 ------------------------------------------------------------------------------


async def test_a_waiting_receipt_shows_its_store_and_scan_time(
    admin_client, phone, owner_conn: asyncpg.Connection, receipts_dir: Path
):
    lark, _ = await two_stores(admin_client)
    body = await sent(phone, "waiting", store=(lark, "nearby"), captured_at=SCANNED)

    async def row() -> dict[str, Any]:
        [batch] = (await admin_client.get("/api/v1/upload-batches")).json()["items"]
        return batch["receipts"][0]

    waiting = await row()
    assert waiting["store"] is None and waiting["hinted_store"] == "Larkspur Market"
    assert datetime.fromisoformat(waiting["captured_at"]) == SCANNED

    # Read: the draft says what it says, and the hint is gone from the row.
    user = await owner_conn.fetchval("SELECT id FROM app_user LIMIT 1")
    from tests.resolution_helpers import make_receipt_purchase

    draft = await make_receipt_purchase(user, lark, [{"raw_text": "KELP", "line_total": "1.00"}])
    await owner_conn.execute(
        "UPDATE ingest_job SET status = 'needs_review', purchase_id = $1 WHERE id = $2",
        uuid.UUID(draft),
        uuid.UUID(body["job"]["id"]),
    )
    read = await row()
    assert read["store"] == "Larkspur Market"
    assert read["hinted_store"] is None and read["captured_at"] is None
    # When it was bought, once it is read and not before (#715).
    bought = await owner_conn.fetchval(
        "SELECT purchased_at FROM purchase WHERE id = $1", uuid.UUID(draft)
    )
    assert waiting["purchased_at"] is None
    assert datetime.fromisoformat(read["purchased_at"]) == bought
    # A date that couldn't be read is not shown as if it had been.
    await owner_conn.execute(
        "UPDATE purchase SET flags = '{purchased_at_unparsed}' WHERE id = $1", uuid.UUID(draft)
    )
    assert (await row())["purchased_at"] is None


async def test_migration_0078_goes_down_and_up(owner_conn: asyncpg.Connection):
    from app.core.db import dispose_engine

    columns = (
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_name = 'receipt_document' AND column_name LIKE 'capture_location_%'"
    )
    run_alembic("downgrade", "0077")
    await dispose_engine()
    try:
        assert await owner_conn.fetchval(columns) == 0
    finally:
        run_alembic("upgrade", "head")
        await dispose_engine()
    assert await owner_conn.fetchval(columns) == 2
