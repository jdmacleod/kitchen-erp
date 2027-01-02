"""The trial of receipts that file themselves, through the pipeline (22, 2Z.2–2Z.5)."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, datetime

import pytest

from app.core.db import get_sessionmaker
from app.ingest.stages import run_stage
from app.models import IngestJob
from app.services import filing_trial
from tests import geo_helpers as gh
from tests import ingest_helpers as ih
from tests.pricebook_helpers import SYNTH, make_location, make_product

no_network = gh.no_network
receipts_dir = ih.receipts_dir
recorded = ih.recorded

__all__ = ["no_network", "receipts_dir", "recorded"]

NUMBER = "0412"


@pytest.fixture(autouse=True)
def _offline(no_network: None, receipts_dir) -> None:
    return None


@pytest.fixture
async def shop(admin_client) -> dict:
    return await make_location(
        admin_client, "Harborview Market", "Harbor Vista", receipt_identifiers=[NUMBER]
    )


async def read(
    client, recorded, owner_conn, *, seed: str = "one", header: dict | None = None, **kw
) -> str:
    """Upload the fixture and run it to review, as if sent two days after the purchase."""
    fixture = ih.load_fixture("supermarket_loyalty")
    responses = copy.deepcopy(fixture.llm_responses)
    responses["header"].update(header or {})
    recorded(responses)
    r = await ih.upload(client, ih.png_bytes(seed), ocr_text=fixture.ocr_text, **kw)
    assert r.status_code == 201, r.text
    job_id = r.json()["job"]["id"]
    await owner_conn.execute(
        "UPDATE ingest_job SET uploaded_at = $1 WHERE id = $2",
        datetime(2026, 3, 6, 20, tzinfo=UTC),
        uuid.UUID(job_id),
    )
    job = await ih.run_job(job_id)
    assert (job.stage, job.status) == ("review", "needs_review")
    return job_id


async def decision(client, job_id: str) -> dict:
    return (await ih.stage_outputs(client, job_id))["file"]


async def purchase_of(client, job_id: str) -> str:
    return (await ih.get_job(client, job_id))["purchase_id"]


async def trial(client) -> dict:
    r = await client.get("/api/v1/receipt-filing/trial")
    assert r.status_code == 200, r.text
    return r.json()


async def commit(client, purchase_id: str) -> None:
    r = await client.post(f"/api/v1/purchases/{purchase_id}/commit")
    assert r.status_code == 200, r.text


async def test_a_clean_receipt_meets_the_bar_and_counts_once_committed(
    admin_client, recorded, owner_conn, shop
):
    job_id = await read(admin_client, recorded, owner_conn)
    result = await decision(admin_client, job_id)
    assert result["met"] is True, result
    assert result["values"]["store"] == shop["id"]
    assert result["values"]["date"] == "2026-03-04"
    before = await trial(admin_client)
    assert (before["target"], before["in_a_row"], before["waiting"]) == (30, 0, 1)

    purchase_id = await purchase_of(admin_client, job_id)
    await commit(admin_client, purchase_id)
    after = await trial(admin_client)
    assert (after["in_a_row"], after["waiting"], after["wrong"]) == (1, 0, [])

    # Reopened and its total corrected, it was wrong after all (2Z.5).
    url = f"/api/v1/purchases/{purchase_id}"
    assert (await admin_client.post(f"{url}/reopen")).status_code == 200
    r = await admin_client.patch(url, json={"total": "31.39"})
    assert r.status_code == 200, r.text
    await commit(admin_client, purchase_id)
    corrected = await trial(admin_client)
    assert corrected["in_a_row"] == 0
    assert [(w["purchase_id"], w["differed"]) for w in corrected["wrong"]] == [
        (purchase_id, ["total"])
    ]

    # Removed, it counts neither way.
    assert (await admin_client.post(f"{url}/remove")).status_code == 200
    removed = await trial(admin_client)
    assert (removed["checked"], removed["wrong"]) == (0, [])


async def test_a_receipt_retyped_by_hand_is_judged_too(admin_client, recorded, owner_conn, shop):
    job_id = await read(admin_client, recorded, owner_conn)
    r = await admin_client.post(f"/api/v1/ingest-jobs/{job_id}/to-manual")
    assert r.status_code == 200, r.text
    product = await make_product(admin_client, "invented oats", "Invented oats")
    body = {
        "vendor_location_id": shop["id"],
        "purchased_at": "2026-03-05T18:00:00Z",  # the day after the one read
        "lines": [{"product_id": product["id"], "qty": "1", "unit": "each", "unit_price": "30.39"}],
    }
    r = await admin_client.put(f"/api/v1/purchases/{r.json()['purchase_id']}", json=body)
    assert r.status_code == 200, r.text
    result = await trial(admin_client)
    assert [w["differed"] for w in result["wrong"]] == [["date"]]


async def test_a_number_found_only_in_the_text_or_shared_misses_the_bar(
    admin_client, recorded, owner_conn, shop
):
    only_text = await read(admin_client, recorded, owner_conn, header={"store_identifier": None})
    result = await decision(admin_client, only_text)
    assert result["values"]["store"] == shop["id"]  # placed, as always, but not certain
    assert result["conditions"]["store"] == "no_store_number"

    await make_location(
        admin_client, "Pellar Grocer", "Pellar Row", coords=SYNTH[1], receipt_identifiers=[NUMBER]
    )
    shared = await decision(
        admin_client, await read(admin_client, recorded, owner_conn, seed="two")
    )
    assert shared["conditions"]["store"] in ("number_shared", "no_store")
    assert shared["met"] is False


async def test_a_number_the_receipt_does_not_print_misses_the_bar(
    admin_client, recorded, owner_conn
):
    store = await make_location(
        admin_client, "Harborview Market", "Harbor Vista", receipt_identifiers=["7733"]
    )
    job_id = await read(admin_client, recorded, owner_conn, header={"store_identifier": "7733"})
    result = await decision(admin_client, job_id)
    assert result["values"]["store"] == store["id"]
    assert result["conditions"]["store"] == "no_store_number"


@pytest.mark.parametrize(("source", "reason"), [("person", None), ("nearby", "no_store_number")])
async def test_a_store_chosen_on_the_phone_is_certain_and_a_nearby_guess_is_not(
    admin_client, recorded, owner_conn, source, reason
):
    store = await make_location(admin_client, "Harborview Market", "Harbor Vista")
    job_id = await read(admin_client, recorded, owner_conn, store=(store["id"], source))
    assert (await decision(admin_client, job_id))["conditions"]["store"] == reason


async def test_a_second_photo_of_the_same_receipt_misses_the_bar(
    admin_client, recorded, owner_conn, shop
):
    await read(admin_client, recorded, owner_conn)
    second = await decision(
        admin_client, await read(admin_client, recorded, owner_conn, seed="two")
    )
    assert {k: v for k, v in second["conditions"].items() if v} == {"twin": "possible_twin"}


_STATE = {
    table: f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.id), '[]') FROM {table} t"
    for table in ("purchase", "purchase_line", "price_observation", "receipt_alias", "product")
}


async def _state(conn) -> dict:
    return {table: await conn.fetchval(sql) for table, sql in _STATE.items()}


async def test_the_stage_changes_nothing_but_its_own_record(
    admin_client, recorded, owner_conn, shop
):
    job_id = uuid.UUID(await read(admin_client, recorded, owner_conn))
    await owner_conn.execute(
        "UPDATE ingest_job SET stage = 'file', status = 'pending' WHERE id = $1", job_id
    )
    before = await _state(owner_conn)
    async with get_sessionmaker()() as db:
        job = await db.get(IngestJob, job_id)
        assert job is not None
        await run_stage(db, job)
    assert await _state(owner_conn) == before


async def test_a_fault_in_the_trial_never_holds_a_receipt_back(
    admin_client, recorded, owner_conn, shop, monkeypatch
):
    async def broken(db, *_):
        await db.execute(filing_trial.text("SELECT 1 / 0"))

    monkeypatch.setattr(filing_trial, "judge", broken)
    job_id = await read(admin_client, recorded, owner_conn)  # asserts it reached review
    assert await decision(admin_client, job_id) == {"ok": False, "error": "unexpected_error"}
    await commit(admin_client, await purchase_of(admin_client, job_id))
    assert (await trial(admin_client))["checked"] == 0


async def test_the_trial_needs_a_session(client):
    assert (await client.get("/api/v1/receipt-filing/trial")).status_code == 401
