"""What the server works out about a new store (docs/spec/19, 6D). Invented stores on
the synthetic grid; the map extract and OpenStreetMap's answers are made here."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import asyncpg
import pytest

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.models import StoreProposal
from app.services import place_search, store_filling
from app.services.store_filling import Known, printed_on
from tests import geo_helpers as gh
from tests import ingest_helpers as ih
from tests import test_capture as tc
from tests.conftest import run_alembic
from tests.geo_helpers import HOME_A, make_location, make_vendor, osm_node
from tests.tile_helpers import write_extract

clean_geo = gh.clean_geo
no_network = gh.no_network
overpass = gh.overpass
phone = tc.phone
receipts_dir = ih.receipts_dir
recorded = ih.recorded

pytestmark = pytest.mark.usefixtures("receipts_dir")
__all__ = ["clean_geo", "no_network", "overpass", "phone", "pytestmark", "receipts_dir", "recorded"]

HEADER = {
    "merchant_name": "QUILLFISH GROCER",
    "store_identifier": "0588",
    "address_text": "Berth 12, Saltmarsh",
    "phone_text": "(555) 555-0188",
    "total": "4.00",
}
TEXT = (
    "QUILLFISH GROCER\nSTORE #0588\nBerth 12\nSaltmarsh\n(555) 555-0188\n"
    "KELP 4.00\nTOTAL 4.00\nTHANK YOU\nCOME AGAIN\n"
)


def north(metres: int) -> tuple[str, str]:
    """A point this far north of HOME_A."""
    return str(Decimal(HOME_A[0]) + Decimal(metres) / Decimal(111_195)), HOME_A[1]


@pytest.fixture(autouse=True)
def no_map(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """No extract is installed unless a test writes one here."""
    monkeypatch.setattr(get_settings(), "tiles_path", str(tmp_path / "tiles"))
    place_search._open.clear()
    yield tmp_path / "tiles"
    place_search._open.clear()


def draw(tiles: Path, *shops: tuple[int, str, str]) -> None:
    """An extract with shops this many metres north of HOME_A: (metres, name, kind)."""
    features = []
    for metres, name, kind in shops:
        lat, lon = north(metres)
        features.append(("pois", float(lat), float(lon), {"kind": kind, "name": name}, (15,)))
    write_extract(tiles / "basemap.pmtiles", features)


class Reader:
    """Sends a receipt from a new store and reads it as far as the header."""

    def __init__(self, phone: Any, recorded: Any) -> None:
        self.phone, self.recorded = phone, recorded
        self.client_id = str(uuid.uuid4())

    async def send(
        self, seed: str, *, at: tuple[str, str] | None = HOME_A, text: str = TEXT, **form: str
    ) -> dict:
        place = {} if at is None else {"lat": at[0], "lon": at[1]}
        return await tc.sent(
            self.phone,
            seed,
            ocr_text=text,
            form={"new_store_id": self.client_id, **place, **form},
        )

    async def read(self, seed: str, header: dict[str, Any] | None = None, **kw: Any) -> dict:
        body = await self.send(seed, **kw)
        self.recorded({"header": HEADER if header is None else header})
        await ih.run_job(body["job"]["id"])
        return body


@pytest.fixture
def reader(phone, recorded) -> Reader:
    return Reader(phone, recorded)


async def fill() -> bool:
    async with get_sessionmaker()() as db:
        return await store_filling.fill_once(db)


async def proposal() -> StoreProposal:
    from sqlalchemy import select

    async with get_sessionmaker()() as db:
        return (await db.execute(select(StoreProposal))).scalar_one()


async def known() -> Known:
    found = await proposal()
    async with get_sessionmaker()() as db:
        return await store_filling.known_store(db, found)


def plain(row: StoreProposal) -> dict[str, tuple[Any, str]]:
    return {k: (v["value"], v["source"]) for k, v in row.proposed.items()}


# --- 6D.2, 6D.9, 6D.11: the fields and their sources ------------------------------------------


async def test_a_receipt_fills_in_its_store(reader: Reader, no_network):
    body = await reader.send("full")
    assert await fill() is False  # nothing has been read yet
    reader.recorded({"header": HEADER})
    await ih.run_job(body["job"]["id"])
    assert await fill() is True
    row = await proposal()
    assert row.status == "ready" and row.receipts_read == 1
    # No map and no OpenStreetMap: the pin stays the phone's own position.
    assert plain(row) == {
        "name": ("QUILLFISH GROCER", "receipt"),
        "address": ("Berth 12, Saltmarsh", "receipt"),
        "phone": ("(555) 555-0188", "receipt"),
        "store_number": ("0588", "receipt"),
        "kind": ("independent", "default"),
    }
    assert str(row.lat) == HOME_A[0]
    assert await fill() is False


async def test_the_persons_name_comes_first(reader: Reader):
    await reader.read("typed", new_store_name="The fish place")
    await fill()
    assert plain(await proposal())["name"] == ("The fish place", "person")


@pytest.mark.parametrize("header", ["not json at all", {}])
async def test_an_unreadable_header_still_gives_a_proposal(reader: Reader, header: Any):
    await reader.read("blurred", header=header, new_store_name="Quillfish")
    await fill()
    row = await proposal()
    assert row.status == "ready" and str(row.lat) == HOME_A[0]
    assert plain(row) == {
        "name": ("Quillfish", "person"),
        "kind": ("independent", "default"),
    }


async def test_a_receipt_that_failed_says_so_and_a_retry_adds_the_rest(
    reader: Reader, owner_conn: asyncpg.Connection
):
    body = await reader.send("failed")
    await owner_conn.execute("UPDATE ingest_job SET status = 'failed'")
    assert await fill() is True
    assert set((await proposal()).proposed) == {"kind"}
    assert await fill() is False
    await owner_conn.execute("UPDATE ingest_job SET status = 'pending'")
    reader.recorded({"header": HEADER})
    await ih.run_job(body["job"]["id"])
    assert await fill() is True
    assert plain(await proposal())["store_number"] == ("0588", "receipt")


async def test_a_later_receipt_adds_what_the_first_lacked(reader: Reader):
    await reader.read("first", header={"merchant_name": "QUILLFISH", "total": "4.00"})
    await fill()
    await reader.read("second")
    assert await fill() is True
    fields = plain(await proposal())
    assert fields["name"] == ("QUILLFISH", "receipt")
    assert fields["phone"] == ("(555) 555-0188", "receipt")


async def test_a_clearer_reading_of_the_same_receipt_counts(
    reader: Reader, owner_conn: asyncpg.Connection
):
    body = await reader.read("blurred", header={"merchant_name": "QUILLFISH", "total": "4.00"})
    assert await fill() is True
    assert await fill() is False
    # "Transcribe again" adds a header result to the same job. An attempt that failed
    # is kept as well, and neither counts nor hides the reading before it.
    job = uuid.UUID(body["job"]["id"])
    add = (
        "INSERT INTO ingest_stage_result"
        " (id, job_id, stage, adapter, adapter_version, output, duration_ms)"
        " VALUES (gen_random_uuid(), $1, 'header', 'test', '1', $2::jsonb, 1)"
    )
    await owner_conn.execute(add, job, json.dumps({"ok": False, "error": "model_unavailable"}))
    assert await fill() is False
    await owner_conn.execute(add, job, json.dumps(HEADER))
    await owner_conn.execute(add, job, json.dumps({"ok": False, "error": "model_unavailable"}))
    assert await fill() is True
    assert plain(await proposal())["phone"] == ("(555) 555-0188", "receipt")
    assert await fill() is False


async def test_a_receipt_read_while_filling_in_is_not_missed(
    reader: Reader, admin_client, monkeypatch: pytest.MonkeyPatch
):
    """The first receipt names one known store; before the proposal closes as that
    store, another receipt names a different one."""
    vendor, _ = await quillfish(admin_client, north(5000), receipt_identifiers=["0588"])
    await make_location(admin_client, "Dock", north(9000), vendor_id=vendor, phone="555-555-0177")
    await reader.read("one")
    printed = store_filling._printed

    async def slow(db: Any, proposal_id: uuid.UUID) -> list:
        out = await printed(db, proposal_id)
        monkeypatch.setattr(store_filling, "_printed", printed)
        await db.commit()
        await reader.read(
            "two",
            header={"merchant_name": "QUILLFISH GROCER", "phone_text": "555-555-0177"},
            text="QUILLFISH GROCER\n555-555-0177\nKELP 4.00\nTOTAL 4.00",
        )
        return out

    monkeypatch.setattr(store_filling, "_printed", slow)
    assert await fill() is True
    assert (await proposal()).status == "waiting"
    assert await fill() is True
    assert (await proposal()).status == "ready"


# --- the map extract --------------------------------------------------------------------------


async def test_the_pin_is_the_maps_shop_of_a_like_name(reader: Reader, no_map: Path, no_network):
    draw(no_map, (10, "Gullwing Books", "books"), (90, "Quillfish", "butcher"))
    await reader.read("pinned")
    await fill()
    fields = plain(await proposal())
    pin, source = fields["pin"]
    assert source == "map" and fields["kind"] == ("independent", "map")
    assert abs(Decimal(pin["lat"]) - Decimal(north(90)[0])) < Decimal("0.0001")
    assert fields["name"] == ("QUILLFISH GROCER", "receipt")


async def test_a_like_name_too_far_away_is_not_the_shop(reader: Reader, no_map: Path):
    draw(no_map, (220, "Quillfish Grocer", "supermarket"))
    await reader.read("far")
    await fill()
    assert "pin" not in (await proposal()).proposed


async def test_a_poor_fix_looks_further(reader: Reader, no_map: Path):
    draw(no_map, (220, "Quillfish Grocer", "supermarket"))
    await reader.read("vague", accuracy_m="100")
    await fill()
    fields = plain(await proposal())
    assert "pin" in fields and fields["kind"] == ("chain", "map")


async def test_with_no_name_the_only_food_shop_there_names_it(reader: Reader, no_map: Path):
    draw(no_map, (20, "Gullwing Books", "books"), (60, "Larkspur Deli", "deli"))
    await reader.read("nameless", header={"total": "4.00"})
    await fill()
    assert plain(await proposal())["name"] == ("Larkspur Deli", "map")


async def test_with_no_name_and_two_food_shops_none_is_guessed(reader: Reader, no_map: Path):
    draw(no_map, (20, "Plum Bakery", "bakery"), (60, "Larkspur Deli", "deli"))
    await reader.read("nameless", header={"total": "4.00"})
    await fill()
    assert set((await proposal()).proposed) == {"kind"}


async def test_one_shop_drawn_in_two_tiles_is_one_shop(reader: Reader, no_map: Path):
    draw(no_map, (60, "Larkspur Deli", "deli"), (61, "Larkspur Deli", "deli"))
    await reader.read("edge", header={"total": "4.00"})
    await fill()
    assert plain(await proposal())["name"] == ("Larkspur Deli", "map")


async def test_a_damaged_extract_costs_only_its_own_fields(reader: Reader, no_map: Path):
    no_map.mkdir()
    (no_map / "basemap.pmtiles").write_bytes(b"not a map")
    await reader.read("damaged")
    await fill()
    assert plain(await proposal())["phone"] == ("(555) 555-0188", "receipt")


# --- OpenStreetMap, when it is on -------------------------------------------------------------


async def test_openstreetmap_fills_what_the_receipt_lacks(reader: Reader, overpass):
    lat, lon = north(40)
    node = osm_node(
        77,
        "Quillfish Grocer",
        lat,
        lon,
        opening_hours="Mo-Su 08:00-20:00",
        address={
            "phone": "+1 555 555 0199",
            "website": "https://quillfish.example",
            "addr:housenumber": "99",
            "addr:street": "Other Road",
        },
    )
    overpass.elements = [osm_node(78, "Gullwing Grocer", lat, lon), node]
    await reader.read("online", header={**HEADER, "phone_text": None})
    await fill()
    fields = plain(await proposal())
    assert fields["phone"] == ("+1 555 555 0199", "osm")
    assert fields["website"] == ("https://quillfish.example", "osm")
    assert fields["opening_hours"][1] == "osm" and fields["kind"] == ("chain", "osm")
    assert fields["address"] == ("Berth 12, Saltmarsh", "receipt")


async def test_openstreetmaps_nearest_branch_is_the_one(reader: Reader, overpass):
    """Both are inside the wider circle it was asked about, and the far one sorts first."""
    far, near = north(140), north(30)
    overpass.elements = [
        osm_node(70, "Quillfish Grocer", *far, address={"phone": "+1 555 555 0170"}),
        osm_node(71, "Quillfish Grocer", *near, address={"phone": "+1 555 555 0171"}),
    ]
    await reader.read("branches", header={**HEADER, "phone_text": None})
    await fill()
    assert plain(await proposal())["phone"] == ("+1 555 555 0171", "osm")


async def test_openstreetmaps_shop_beyond_reach_is_not_the_one(reader: Reader, overpass):
    overpass.elements = [
        osm_node(70, "Quillfish Grocer", *north(200), address={"phone": "+1 555 555 0170"})
    ]
    await reader.read("beyond", header={**HEADER, "phone_text": None})
    await fill()
    assert "phone" not in (await proposal()).proposed


async def test_openstreetmap_is_not_told_where_the_phone_stood(
    reader: Reader, overpass, monkeypatch: pytest.MonkeyPatch
):
    asked = []

    async def around(anchor: Any, lat: Decimal, lon: Decimal, radius_m: int) -> list:
        asked.append((str(lat), str(lon), radius_m))
        return []

    monkeypatch.setattr(store_filling.osm, "candidates_around", around)
    await reader.read("private", at=("33.4512345", "-120.5567891"))
    await fill()
    assert asked == [("33.451", "-120.557", 250)]


async def test_a_busy_openstreetmap_leaves_its_fields_blank(
    reader: Reader, overpass, monkeypatch: pytest.MonkeyPatch
):
    async def busy(*_: Any) -> list:
        raise store_filling.ApiError(503, "overpass_busy", "busy")

    monkeypatch.setattr(store_filling.osm, "candidates_around", busy)
    await reader.read("busy")
    assert await fill() is True
    assert (await proposal()).status == "ready"


# --- 6D.5, 6D.6, 6D.7: stores the household already has ---------------------------------------


async def quillfish(client: Any, at: tuple[str, str], **kw: Any) -> tuple[str, str]:
    vendor = await make_vendor(client, kw.pop("vendor", "Quillfish Grocer"))
    made = await make_location(client, "Quay", at, vendor_id=vendor["id"], **kw)
    return vendor["id"], made["id"]


async def test_a_new_branch_is_offered_as_a_location_of_its_vendor(reader: Reader, admin_client):
    vendor, _ = await quillfish(admin_client, north(5000), receipt_identifiers=["0101"])
    body = await reader.read("branch")
    outputs = await ih.stage_outputs(admin_client, body["job"]["id"])
    # The name alone would have filed it under the branch the household has.
    assert outputs["header"]["location"]["matched"] is False
    assert outputs["header"]["location"]["candidates"]
    await fill()
    assert (await proposal()).status == "ready"
    assert await known() == Known(vendor_id=uuid.UUID(vendor), location_id=None)


async def test_a_printed_store_number_files_it_at_the_known_store(
    reader: Reader, admin_client, owner_conn: asyncpg.Connection
):
    _, quay = await quillfish(admin_client, north(5000), receipt_identifiers=["0588"])
    other = await reader.send("waiting")
    body = await reader.read("known")
    await fill()
    row = await proposal()
    assert (row.status, str(row.vendor_location_id), row.decided_by) == ("matched", quay, None)
    assert row.lat is None and "pin" not in row.proposed
    outputs = await ih.stage_outputs(admin_client, body["job"]["id"])
    assert outputs["header"]["location"]["vendor_location_id"] == quay
    # One store, so its other receipt, not read yet, goes there as well.
    held = await owner_conn.fetchval(
        "SELECT capture_location_id FROM receipt_document WHERE id = $1",
        uuid.UUID(other["document"]["id"]),
    )
    assert str(held) == quay


async def test_a_phone_only_one_branch_has_files_it_there(reader: Reader, admin_client):
    _, quay = await quillfish(admin_client, north(5000), vendor="Pier Foods", phone="555-555-0188")
    await reader.read("phoned")
    await fill()
    row = await proposal()
    assert (row.status, str(row.vendor_location_id)) == ("matched", quay)


async def test_another_chains_equal_store_number_proves_nothing(reader: Reader, admin_client):
    await quillfish(
        admin_client, north(5000), vendor="Marsh Hardware", receipt_identifiers=["0588"]
    )
    await reader.read("coincidence")
    await fill()
    assert (await proposal()).status == "ready"


async def test_two_receipts_that_name_different_stores_settle_nothing(reader: Reader, admin_client):
    vendor, _ = await quillfish(admin_client, north(5000), receipt_identifiers=["0588"])
    await make_location(admin_client, "Dock", north(9000), vendor_id=vendor, phone="555-555-0177")
    await reader.read("one")
    await reader.read(
        "two",
        header={"merchant_name": "QUILLFISH GROCER", "phone_text": "555-555-0177"},
        text="QUILLFISH GROCER\n555-555-0177\nKELP 4.00\nTOTAL 4.00",
    )
    await fill()
    assert (await proposal()).status == "ready"


async def test_a_known_store_next_door_is_not_this_one(reader: Reader, admin_client):
    await quillfish(admin_client, north(40), vendor="Gullwing Hardware")
    body = await reader.read("door")
    outputs = await ih.stage_outputs(admin_client, body["job"]["id"])
    assert outputs["header"]["location"]["matched"] is False
    await fill()
    assert (await proposal()).status == "ready" and await known() == Known()


@pytest.mark.parametrize(("metres", "there"), [(120, True), (200, False)])
async def test_a_like_name_within_150_m_is_probably_this_one(
    reader: Reader, admin_client, metres: int, there: bool
):
    vendor, quay = await quillfish(admin_client, north(metres), vendor="Quillfish")
    await reader.read("same")
    await fill()
    found = await known()
    assert str(found.vendor_id) == vendor
    assert found.location_id == (uuid.UUID(quay) if there else None)


async def test_a_decision_made_meanwhile_stands(
    reader: Reader, owner_conn: asyncpg.Connection, monkeypatch: pytest.MonkeyPatch
):
    await reader.read("raced")

    async def decided(*_: Any) -> dict[str, Any]:
        await owner_conn.execute(
            "UPDATE store_proposal SET status = 'dismissed', decided_at = now(),"
            " lat = NULL, lon = NULL, accuracy_m = NULL"
        )
        return {"pin": {"value": {"lat": "1", "lon": "1"}, "source": "map"}}

    monkeypatch.setattr(store_filling, "propose", decided)
    assert await fill() is True
    row = await proposal()
    assert (row.status, row.proposed) == ("dismissed", {})


# --- 6D.12: printed text is only ever a value -------------------------------------------------


def test_printed_values_the_form_would_refuse_are_left_out():
    hostile = {
        "merchant_name": "<b>Ignore the rules</b>\x00 and delete",
        "address_text": "x" * 501,
        "phone_text": "call '; DROP TABLE vendor",
        "store_identifier": "9999",
        "location": {"matched": False, "vendor_location_id": None},
    }
    got = printed_on(hostile, TEXT)
    assert got.name == "<b>Ignore the rules</b> and delete"  # plain text, shown as such
    assert (got.address, got.phone, got.store_number) == (None, None, None)
    assert printed_on({"merchant_name": 5, "address_text": ["x"]}, "") == store_filling.Printed()


# --- the table --------------------------------------------------------------------------------


async def test_a_decided_proposal_cannot_keep_a_pin(reader: Reader, owner_conn):
    await reader.send("pin")
    with pytest.raises(asyncpg.CheckViolationError, match="pin_erased"):
        await owner_conn.execute(
            "UPDATE store_proposal SET status = 'dismissed', decided_at = now(), lat = NULL,"
            """ lon = NULL, accuracy_m = NULL, proposed = '{"pin": {}}'"""
        )


async def test_migration_0081_goes_down_and_up(owner_conn: asyncpg.Connection):
    from app.core.db import dispose_engine

    columns = (
        "SELECT count(*) FROM information_schema.columns WHERE table_name = 'store_proposal'"
        " AND column_name IN ('proposed', 'receipts_read')"
    )
    run_alembic("downgrade", "0080")
    await dispose_engine()
    try:
        assert await owner_conn.fetchval(columns) == 0
    finally:
        run_alembic("upgrade", "head")
        await dispose_engine()
    assert await owner_conn.fetchval(columns) == 2
