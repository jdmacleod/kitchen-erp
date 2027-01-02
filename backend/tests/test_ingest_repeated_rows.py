"""A repeated item row read once, and what a store's savings meant before (issue 654).

Every receipt here is invented: store, item words and amounts.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.ingest import structure
from app.ingest.lines import reconcile
from app.ingest.schemas import ReceiptLine, ReceiptLines
from app.models import Purchase, PurchaseLine
from app.services import saving_habits
from app.services.normalize import normalize_receipt_text
from tests import ingest_helpers as ih
from tests.pricebook_helpers import SYNTH, make_location
from tests.resolution_helpers import make_receipt_purchase

receipts_dir = ih.receipts_dir
recorded = ih.recorded

TEXT = """\
JUNIPER MARKET
LANTERN OATS 4.25 F
MOSSGLEN RICE 3.60 F
Club Savings 0.90
MOSSGLEN RICE 3.60 F
Club Savings 0.90
HARBOUR BEANS 1.15 F
TAX 0.00
BALANCE 12.60
VISA 12.60
"""
OATS = ("LANTERN OATS 4.25 F", "item", "4.25")
RICE = ("MOSSGLEN RICE 3.60 F", "item", "3.60")
CLUB = ("Club Savings 0.90", "discount", "0.90")
BEANS = ("HARBOUR BEANS 1.15 F", "item", "1.15")
READ_ONCE = (OATS, CLUB, RICE, CLUB, BEANS)


def _post(*rows, text=TEXT, total: str | None = "12.60", wordings=frozenset()):
    result = ReceiptLines(
        lines=[
            ReceiptLine(
                raw_text=row[0],
                line_kind=row[1],
                line_total=Decimal(row[2]),
                parent_index=row[3] if len(row) > 3 else None,
            )
            for row in rows
        ]
    )
    return structure.post_passes(
        result, text, None if total is None else Decimal(total), None, wordings
    )


def _off_by(passes, total: str) -> Decimal:
    return Decimal(reconcile(passes.lines, Decimal(total), None)["difference"])


def _shape(passes):
    return [(x.raw_text, x.line_total, x.parent_seq) for x in passes.lines]


# --- a lost copy put back -----------------------------------------------------


def test_a_lost_copy_goes_back_in_its_place_when_the_receipt_then_adds_up():
    passes = _post(*READ_ONCE)
    nothing = Decimal("0")
    assert _shape(passes) == [
        ("LANTERN OATS 4.25 F", Decimal("4.25"), None),
        ("MOSSGLEN RICE 3.60 F", Decimal("3.60"), None),
        ("Club Savings 0.90", nothing, 2),
        ("MOSSGLEN RICE 3.60 F", Decimal("3.60"), None),
        ("Club Savings 0.90", nothing, 4),
        ("HARBOUR BEANS 1.15 F", Decimal("1.15"), None),
    ]
    assert [x.seq for x in passes.lines if "repeated_row_restored" in x.flags] == [2]
    assert passes.unread_rows == []


def test_a_saving_the_model_named_an_item_for_follows_its_printed_place():
    # The model named the oats for the first saving: the rice above it was missing.
    passes = _post(OATS, (*CLUB, 0), RICE, (*CLUB, 2), BEANS)
    assert [x.parent_seq for x in passes.lines if x.line_kind == "discount"] == [2, 4]


def test_a_receipt_that_adds_up_is_never_given_another_copy():
    # The transcript printed a row twice, and the receipt adds up with it once.
    passes = _post(
        OATS, RICE, text=f"{OATS[0]}\n{RICE[0]}\n{RICE[0]}\nBALANCE 7.85\n", total="7.85"
    )
    assert len(passes.lines) == 2
    assert passes.unread_rows == []


def test_two_copies_read_as_one_line_lose_none():
    both = ("MOSSGLEN RICE 3.60 F", "item", "7.20")
    passes = _post(OATS, both, BEANS, total="20.00")
    assert len(passes.lines) == 3
    assert passes.unread_rows == []


@pytest.mark.parametrize("total", ["20.00", None])
def test_a_copy_that_does_not_settle_the_receipt_is_listed_not_added(total):
    passes = _post(*READ_ONCE, total=total)
    assert len(passes.lines) == 5
    assert passes.unread_rows == ["MOSSGLEN RICE 3.60 F"]
    # Its twin is a line with the same text: review passes over that one.
    assert passes.checks["repeats_read"] == {"MOSSGLEN RICE 3.60 F": 1}


def test_a_repeat_printed_under_the_total_is_not_a_lost_copy():
    text = f"{OATS[0]}\n{RICE[0]}\nBALANCE 20.00\n{RICE[0]}\n"
    assert _post(OATS, RICE, text=text, total="20.00").unread_rows == []


# --- what the store's savings meant before ------------------------------------

KNOWN = frozenset({"CLUB SAVINGS"})
MISREAD = (OATS, RICE, CLUB, RICE, CLUB, ("HARBOUR BEANS 1.15 F", "item", "0.15"))


def test_a_known_notice_counts_for_nothing_on_a_receipt_that_stays_off():
    assert _off_by(_post(*MISREAD), "12.60") == Decimal("-2.80")
    passes = _post(*MISREAD, wordings=KNOWN)
    # What is left is the misread beans alone.
    assert _off_by(passes, "12.60") == Decimal("-1.00")
    savings = [x for x in passes.lines if x.line_kind == "discount"]
    assert [x.in_price_amount for x in savings] == [Decimal("0.90")] * 2
    assert all("saving_in_price_by_habit" in x.flags for x in savings)


def test_a_known_notice_is_still_taken_off_when_the_total_says_so():
    # The same wording, on a receipt that adds up with the savings taken off.
    text = f"{OATS[0]}\n{RICE[0]}\n{CLUB[0]}\nBALANCE 6.95\n"
    passes = _post(OATS, RICE, CLUB, text=text, total="6.95", wordings=KNOWN)
    assert passes.lines[2].line_total == Decimal("0.90")
    assert passes.lines[2].flags == ["parent_inferred"]


def test_a_known_notice_is_left_when_counting_it_out_goes_further_off():
    text = f"{OATS[0]}\n{RICE[0]}\n{CLUB[0]}\nBALANCE 5.00\n"
    passes = _post(OATS, RICE, CLUB, text=text, total="5.00", wordings=KNOWN)
    assert passes.lines[2].line_total == Decimal("0.90")
    assert passes.lines[2].in_price_amount is None


def test_another_wording_at_the_store_is_not_assumed():
    passes = _post(*MISREAD, wordings=frozenset({"STAFF COUPON"}))
    assert _off_by(passes, "12.60") == Decimal("-2.80")


# --- the history a wording needs ----------------------------------------------


async def _receipt(admin, location, *, subtracted=False, status="committed", flags=()) -> None:
    saving = {"raw_text": CLUB[0], "line_kind": "discount", "parent": 1, "line_total": "0.90"}
    if not subtracted:
        saving |= {"line_total": "0", "in_price_amount": "0.90"}
    rows = [{"raw_text": RICE[0], "line_total": "3.60"}, saving]
    pid = await make_receipt_purchase(admin.id, location["id"], rows, total="3.60")
    async with get_sessionmaker()() as db:
        purchase = await db.get(Purchase, uuid.UUID(pid))
        purchase.status, purchase.flags = status, list(flags)
        line = (
            await db.execute(
                select(PurchaseLine).where(
                    PurchaseLine.purchase_id == purchase.id, PurchaseLine.line_kind == "discount"
                )
            )
        ).scalar_one()
        line.raw_text_norm = normalize_receipt_text(line.raw_text)
        await db.commit()


async def _known(location) -> frozenset[str]:
    async with get_sessionmaker()() as db:
        return await saving_habits.in_price_wordings(db, uuid.UUID(location["vendor"]["id"]))


async def test_a_wording_is_known_after_three_committed_receipts_agree(admin_client, admin):
    store = await make_location(admin_client, "Juniper Market", "Juniper Market Harbour")
    other = await make_location(admin_client, "Lantern Row Grocery", "Lantern Row", coords=SYNTH[1])
    await _receipt(admin, store)
    await _receipt(admin, store)
    await _receipt(admin, store, status="draft")
    await _receipt(admin, store, flags=["reconcile_mismatch"])
    await _receipt(admin, store, flags=["total_missing"])
    assert await _known(store) == frozenset()
    await _receipt(admin, store)
    assert await _known(store) == KNOWN
    assert await _known(other) == frozenset()


async def test_one_receipt_that_took_it_off_leaves_the_wording_unknown(admin_client, admin):
    store = await make_location(admin_client, "Juniper Market", "Juniper Market Harbour")
    for _ in range(4):
        await _receipt(admin, store)
    await _receipt(admin, store, subtracted=True)
    assert await _known(store) == frozenset()


async def test_reading_and_rechecking_use_the_stores_history(
    admin_client, admin, receipts_dir, recorded
):
    fixture = ih.load_fixture("repeated_item_row")
    lines = fixture.llm_responses["lines"]["lines"]
    lines.insert(1, dict(lines[2]))  # both copies read
    lines[5]["line_total"] = "0.15"  # and the beans misread
    recorded(fixture)
    store = await make_location(admin_client, "Juniper Market", "Juniper Market Harbour")

    _, job = await ih.upload_fixture(admin_client, fixture)
    await ih.run_job(job["id"])
    first = (await ih.stage_outputs(admin_client, job["id"]))["lines"]
    assert first["reconciliation"]["difference"] == "-2.80"

    for _ in range(3):
        await _receipt(admin, store)
    purchase = f"/api/v1/purchases/{first['purchase_id']}"
    r = await admin_client.patch(purchase, json={"vendor_location_id": store["id"]})
    assert r.status_code == 200, r.text
    r = await admin_client.post(f"{purchase}/rereads", json={"mode": "check"})
    assert r.status_code in (200, 201), r.text
    assert r.json()["proposal"]["after"]["reconciliation"]["difference"] == "-1.00"

    fixture.name = "again"  # another image: the same one is the same upload
    _, job = await ih.upload_fixture(admin_client, fixture)
    await ih.run_job(job["id"])
    outputs = await ih.stage_outputs(admin_client, job["id"])
    assert outputs["header"]["location"]["vendor_id"] == store["vendor"]["id"]
    assert outputs["lines"]["reconciliation"]["difference"] == "-1.00"
