"""The unified inbox (docs/spec/09, UI-2.11 and UI-2.15). Invented vendors and the
synthetic geography only."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import update

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.models import IngestJob, Purchase, PurchaseLine
from app.schemas.inbox import InboxItem
from app.services import inbox as inbox_service
from app.services import pricebook
from tests import ingest_helpers as ih
from tests.pricebook_helpers import make_location, make_product, shelf
from tests.resolution_helpers import make_receipt_purchase

receipts_dir = ih.receipts_dir


async def get_inbox(client: httpx.AsyncClient) -> dict:
    r = await client.get("/api/v1/inbox")
    assert r.status_code == 200, r.text
    return r.json()


async def set_purchase(purchase_id: str, **values) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Purchase).where(Purchase.id == uuid.UUID(purchase_id)).values(**values)
        )
        await db.commit()


async def set_job(job_id: str, **values) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(
            update(IngestJob).where(IngestJob.id == uuid.UUID(job_id)).values(**values)
        )
        await db.commit()


async def upload_job(client: httpx.AsyncClient, seed: str) -> str:
    r = await ih.upload(
        client, ih.png_bytes(seed), ocr_text="TIDELINE MARKET\nMILK 3.49\nTOTAL 3.49"
    )
    assert r.status_code == 201, r.text
    return r.json()["job"]["id"]


LINES = [
    {"raw_text": "OAT BEV 1L", "line_total": "3.49"},
    {"raw_text": "BAG FEE", "line_total": "0.10"},
]


async def test_requires_a_session(client: httpx.AsyncClient):
    assert (await client.get("/api/v1/inbox")).status_code == 401


async def test_empty_inbox_is_empty_not_an_error(admin_client: httpx.AsyncClient):
    body = await get_inbox(admin_client)
    assert body == {
        "items": [],
        "reading": {
            "count": 0,
            "photos": 0,
            "pages": 0,
            "oldest_at": None,
            "stalled": False,
            "lookups_overdue": 0,
            "lookups_since": None,
            "batch_done": None,
            "batch_of": None,
            "minutes_left": None,
        },
        "questions": {"left": 0, "more": 0},
    }


async def test_a_draft_receipt_is_an_item_with_its_day_and_line_count(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    # The year as the household sees it, which is what decides whether it shows.
    this_year = datetime.now(ZoneInfo(get_settings().household_timezone)).year
    pid = await make_receipt_purchase(
        admin.id, loc["id"], LINES, purchased_at=datetime(this_year, 9, 24, 18, 0, tzinfo=UTC)
    )
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "receipt"
    # 18:00 UTC is still Sep 24 in the household timezone.
    assert item["title"] == "Finish the Tideline Market receipt from Sep 24"
    assert item["detail"] == "2 lines ready to review and commit."
    assert (item["action_label"], item["action_route"]) == ("Review", f"/shop/purchases/{pid}")


async def test_a_receipt_from_another_year_says_which(admin_client, admin):
    # Found by /devex-review: a receipt dated years back read "Finish the Jul 30
    # receipt", as if it were from this summer.
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    await make_receipt_purchase(
        admin.id, loc["id"], LINES, purchased_at=datetime(2020, 7, 30, 18, 0, tzinfo=UTC)
    )
    [item] = (await get_inbox(admin_client))["items"]
    assert item["title"] == "Finish the Tideline Market receipt from Jul 30, 2020"


async def test_two_receipts_from_one_day_name_their_stores(admin_client, admin):
    # Regression: ISSUE-002 — two drafts from one day both read "Finish the Oct 12 receipt"
    # Found by /qa on 2026-10-12
    # Report: QA run 2026-10-12, kept outside the repository (it was run on household data)
    day = datetime(datetime.now(UTC).year, 9, 24, 18, 0, tzinfo=UTC)
    for name in ("Tideline Market", "Harbor Light Grocer"):
        loc = await make_location(admin_client, name, name)
        await make_receipt_purchase(admin.id, loc["id"], LINES, purchased_at=day)
    titles = sorted(item["title"] for item in (await get_inbox(admin_client))["items"])
    assert titles == [
        "Finish the Harbor Light Grocer receipt from Sep 24",
        "Finish the Tideline Market receipt from Sep 24",
    ]


async def test_a_draft_without_a_location_asks_for_one(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES[:1])
    await set_purchase(pid, vendor_location_id=None)
    [item] = (await get_inbox(admin_client))["items"]
    assert item["detail"] == "1 line read. Choose where you shopped to commit it."
    assert item["action_label"] == "Choose location"


async def test_a_receipt_with_no_lines_read_asks_for_the_lines(admin_client, admin):
    # Not "0 lines read. Choose where you shopped": the location is not the problem.
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], [], total="0")
    await set_purchase(pid, vendor_location_id=None)
    [item] = (await get_inbox(admin_client))["items"]
    assert item["detail"] == "No lines could be read. Add them from the receipt image."
    assert (item["action_label"], item["action_route"]) == ("Add lines", f"/shop/purchases/{pid}")


async def test_committing_a_read_receipt_finishes_its_job(admin_client, admin, receipts_dir: Path):
    # The Receipts page reads the job; a job left at needs_review kept saying
    # "ready to review" for a purchase already in the price book.
    job = await upload_job(admin_client, "committed receipt")
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES[:1])
    await set_job(job, purchase_id=uuid.UUID(pid), status="needs_review", stage="review")
    r = await admin_client.post(f"/api/v1/purchases/{pid}/commit")
    assert r.status_code == 200, r.text
    listed = (await admin_client.get(f"/api/v1/ingest-jobs/{job}")).json()
    assert (listed["status"], listed["stage"]) == ("done", "committed")


async def test_committed_purchases_are_not_items(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], [{**LINES[0], "line_kind": "fee"}])
    await set_purchase(pid, status="committed")
    assert (await get_inbox(admin_client))["items"] == []


async def test_a_receipt_being_read_is_reading_not_an_item(admin_client, admin, receipts_dir: Path):
    job = await upload_job(admin_client, "reading")
    body = await get_inbox(admin_client)
    assert body["items"] == []
    assert body["reading"]["count"] == 1
    assert body["reading"]["stalled"] is False
    # The pipeline creates the draft while it is still reading; that draft is not
    # yet something to finish.
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES)
    await set_job(job, purchase_id=uuid.UUID(pid))
    assert (await get_inbox(admin_client))["items"] == []


async def test_reading_says_when_it_has_stalled(admin_client, receipts_dir: Path):
    job = await upload_job(admin_client, "stalled")
    await set_job(job, created_at=datetime.now(UTC) - timedelta(minutes=20))
    reading = (await get_inbox(admin_client))["reading"]
    assert reading["count"] == 1
    assert reading["stalled"] is True


async def test_a_long_queue_that_is_moving_has_not_stalled(
    admin_client, receipts_dir: Path, owner_conn
):
    # The last of a batch has waited 20 minutes, but a stage finished a minute ago.
    job = await upload_job(admin_client, "queued behind others")
    await set_job(job, created_at=datetime.now(UTC) - timedelta(minutes=20))
    await owner_conn.execute(
        "INSERT INTO ingest_stage_result (id, job_id, stage, adapter, adapter_version, output,"
        " duration_ms, created_at) VALUES ($1, $2::uuid, 'ocr', 'tesseract', '5', '{}', 900,"
        " now() - interval '1 minute')",
        uuid.uuid4(),
        job,
    )
    assert (await get_inbox(admin_client))["reading"]["stalled"] is False


async def test_a_failed_read_is_one_item_and_its_draft_is_not_repeated(
    admin_client, admin, receipts_dir: Path
):
    job = await upload_job(admin_client, "failed")
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES)
    await set_job(job, status="failed", last_error="no_ocr_text", purchase_id=uuid.UUID(pid))
    body = await get_inbox(admin_client)
    [item] = body["items"]
    assert item["kind"] == "receipt_failed"
    assert item["error_code"] == "no_ocr_text"
    assert item["action_label"] == "Open receipt"
    assert item["action_route"] == f"/shop/receipts?job={job}"
    assert body["reading"]["count"] == 0


async def test_a_failed_read_leaves_once_its_draft_is_committed(
    admin_client, admin, receipts_dir: Path
):
    job = await upload_job(admin_client, "failed-then-committed")
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES)
    await set_job(job, status="failed", last_error="no_ocr_text", purchase_id=uuid.UUID(pid))
    await set_purchase(pid, status="committed")
    kinds = [i["kind"] for i in (await get_inbox(admin_client))["items"]]
    assert kinds == ["identify"]  # its unmatched lines, not the old failure

    # Reopened, it is a purchase to finish again, not a failed read.
    await set_purchase(pid, status="reviewed")
    items = (await get_inbox(admin_client))["items"]
    [item] = [i for i in items if i["kind"] != "identify"]
    assert (item["kind"], item["action_route"]) == ("receipt", f"/shop/purchases/{pid}")


async def test_a_failed_read_without_a_purchase_is_an_item(admin_client, receipts_dir: Path):
    job = await upload_job(admin_client, "failed-no-draft")
    await set_job(job, status="failed", last_error="no_ocr_text", purchase_id=None)
    [item] = (await get_inbox(admin_client))["items"]
    assert (item["kind"], item["action_route"]) == ("receipt_failed", f"/shop/receipts?job={job}")


async def test_unmatched_lines_are_one_aggregate_item(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    first = await make_receipt_purchase(
        admin.id, loc["id"], LINES, purchased_at=datetime(2026, 9, 10, 17, tzinfo=UTC)
    )
    second = await make_receipt_purchase(
        admin.id, loc["id"], LINES[:1], purchased_at=datetime(2026, 9, 20, 17, tzinfo=UTC)
    )
    for pid in (first, second):
        await set_purchase(pid, status="committed")
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "identify"
    assert item["title"] == "3 receipt lines to identify"
    assert item["action_route"] == "/shop/receipts/identify"
    assert item["created_at"].startswith("2026-09-10")


async def test_one_unmatched_line_reads_singular(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES[:1])
    await set_purchase(pid, status="committed")
    [item] = (await get_inbox(admin_client))["items"]
    assert item["title"] == "1 receipt line to identify"


def every_bridge_counts(monkeypatch) -> None:
    """These products are in no recipe; which ones count is test_bridges_worth_doing's."""
    monkeypatch.setattr(pricebook, "BRIDGE_MIN_BOUGHT_DAYS", 0)


async def test_products_needing_a_bridge_are_one_aggregate_item(admin_client, monkeypatch):
    every_bridge_counts(monkeypatch)
    loc = await make_location(admin_client, "Pellar Grocer", "Pellar Grocer")
    flour = await make_product(admin_client, "Flour", "Bulk flour")
    meal = await make_product(admin_client, "Cornmeal", "Coarse cornmeal")
    await shelf(admin_client, flour["id"], loc["id"], "0.89", qty="1", unit="cup")
    await shelf(admin_client, flour["id"], loc["id"], "0.95", qty="2", unit="cup")
    await shelf(admin_client, meal["id"], loc["id"], "0.70", qty="1", unit="cup")
    # Cornmeal is on the standard list, so it also waits to be linked (issue 189).
    [item] = [i for i in (await get_inbox(admin_client))["items"] if i["kind"] == "bridge"]
    assert item["title"] == "2 products need a density before their prices compare"
    assert item["detail"] == "Each is added once, on its ingredient."
    assert item["action_label"] == "Add densities"
    assert item["action_route"] == "/catalog/bridges#products"


async def test_one_product_needing_a_pack_reads_singular(admin_client, monkeypatch):
    every_bridge_counts(monkeypatch)
    loc = await make_location(admin_client, "Pellar Grocer", "Pellar Grocer")
    flour = await make_product(admin_client, "Flour", "Bulk flour")
    await shelf(admin_client, flour["id"], loc["id"], "4.10")  # "each" with no pack size
    [item] = [i for i in (await get_inbox(admin_client))["items"] if i["kind"] == "bridge"]
    assert item["title"] == "1 product needs a pack size before its prices compare"
    assert item["action_label"] == "Set packs"


async def test_a_product_failing_two_ways_counts_once(admin_client, monkeypatch):
    every_bridge_counts(monkeypatch)
    loc = await make_location(admin_client, "Pellar Grocer", "Pellar Grocer")
    flour = await make_product(admin_client, "Flour", "Bulk flour")
    await shelf(admin_client, flour["id"], loc["id"], "0.89", qty="1", unit="cup")
    await shelf(admin_client, flour["id"], loc["id"], "4.10")  # "each" with no pack size
    [item] = [i for i in (await get_inbox(admin_client))["items"] if i["kind"] == "bridge"]
    assert item["title"] == "1 product needs a bridge before its prices compare"
    assert item["detail"] == "1 needs a pack size and 1 a density."
    assert item["action_label"] == "Review"


async def test_items_are_oldest_first_across_kinds(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    identify = await make_receipt_purchase(
        admin.id, loc["id"], LINES[:1], purchased_at=datetime(2020, 1, 5, tzinfo=UTC)
    )
    await set_purchase(identify, status="committed")
    await make_receipt_purchase(admin.id, loc["id"], LINES)  # created now
    kinds = [i["kind"] for i in (await get_inbox(admin_client))["items"]]
    assert kinds == ["identify", "receipt"]


async def test_receipts_come_before_products_and_the_catalog_backlog(
    admin_client, monkeypatch: pytest.MonkeyPatch
):
    """Needs you puts a person's receipts first, however old the catalog's work is."""
    now = datetime.now(UTC)

    def row(kind: str, days_old: int) -> InboxItem:
        return InboxItem(
            kind=kind,
            title=kind,
            detail="",
            action_label="Review",
            action_route=f"/{kind}",
            created_at=now - timedelta(days=days_old),
        )

    async def found(db):
        return [
            row("bridge", 90),
            row("recipe", 60),
            row("product_update", 30),
            row("identify", 5),
            row("receipt", 1),
            row("receipt_held", 3),
        ]

    monkeypatch.setattr(inbox_service, "_KINDS", [("all", found)])
    kinds = [i["kind"] for i in (await get_inbox(admin_client))["items"]]
    assert kinds == ["identify", "receipt_held", "receipt", "product_update", "bridge", "recipe"]


async def test_a_failing_kind_fails_the_request_rather_than_hiding(
    admin_client, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    async def broken(db):
        raise RuntimeError("bridge query failed")

    monkeypatch.setattr(inbox_service, "_KINDS", [*inbox_service._KINDS[:3], ("bridge", broken)])
    with pytest.raises(RuntimeError):
        # ASGITransport re-raises unhandled errors; in production this is a 500.
        await admin_client.get("/api/v1/inbox")
    assert any(r.message == "inbox.kind_failed" and r.kind == "bridge" for r in caplog.records)


async def test_it_says_how_many_of_the_weeks_questions_are_left(admin_client, admin):
    """22, UI-11.7: at most ten, whatever waits on the queues' own pages."""
    assert (await get_inbox(admin_client))["questions"] == {"left": 0, "more": 0}
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    lines = [{"raw_text": f"THING {i:02}", "line_total": "1.00"} for i in range(13)]
    pid = await make_receipt_purchase(admin.id, loc["id"], lines, total="13.00")
    async with get_sessionmaker()() as db:
        await db.execute(update(PurchaseLine).values(raw_text_norm=PurchaseLine.raw_text))
        await db.commit()
    assert (await admin_client.post(f"/api/v1/purchases/{pid}/commit")).status_code == 200
    assert (await get_inbox(admin_client))["questions"] == {"left": 10, "more": 3}
    [first, *_] = (await admin_client.get("/api/v1/weekly-review")).json()["items"]
    await admin_client.post(f"/api/v1/weekly-review/{first['id']}/skip")
    assert (await get_inbox(admin_client))["questions"] == {"left": 9, "more": 3}


# --- held receipts (issue 121, ruling R2) ------------------------------------


async def test_a_draft_far_off_its_total_is_held_for_a_careful_look(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES, total="1.20")
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "receipt_held"
    assert item["title"].startswith("The Tideline Market receipt from ")
    assert item["title"].endswith(" needs a careful look")
    assert item["detail"] == (
        "Its lines add up to $3.59, but the receipt says $1.20. The flagged lines are shown first."
    )
    assert item["action_route"] == f"/shop/purchases/{pid}"


async def test_a_small_gap_stays_an_ordinary_receipt_row(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    await make_receipt_purchase(admin.id, loc["id"], LINES, total="3.30")
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "receipt"


async def test_an_unprinted_amount_holds_a_draft_with_a_small_gap(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    lines = [{**LINES[0], "flags": ["not_in_scan"]}, LINES[1]]
    await make_receipt_purchase(admin.id, loc["id"], lines, total="3.30")
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "receipt_held"


async def test_a_reopened_purchase_is_never_held(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES, total="1.20")
    await set_purchase(pid, status="reviewed")
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "receipt"


async def test_header_tax_counts_toward_the_lines_when_no_line_carries_it(admin_client, admin):
    loc = await make_location(admin_client, "Tideline Market", "Tideline Market")
    pid = await make_receipt_purchase(admin.id, loc["id"], LINES, total="3.89")
    await set_purchase(pid, tax=Decimal("0.30"))
    [item] = (await get_inbox(admin_client))["items"]
    assert item["kind"] == "receipt"
    body = (await admin_client.get(f"/api/v1/purchases/{pid}")).json()
    assert (body["trust"], body["held"], body["lines_total"]) == ("adds_up", False, "3.8900")
