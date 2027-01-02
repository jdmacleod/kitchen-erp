"""Answering a row the reader did not read as a line (issue 676). Every name and
amount is invented."""

from __future__ import annotations

import uuid

import httpx
import pytest

from app.core.db import get_sessionmaker
from app.models import Purchase
from app.services.reread import _keep_answers
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase

ROW = "ECPN MILLSTONE 1.35"


@pytest.fixture
async def draft(admin_client: httpx.AsyncClient, admin) -> str:
    """A draft whose one line comes to the total, with the same row unread twice."""
    location = await make_location(admin_client, "Juniper Market", "Juniper Row")
    rows = [{"raw_text": "MILLSTONE FLOUR 2.99", "line_total": "2.99"}]
    pid = await make_receipt_purchase(admin.id, location["id"], rows, total="2.99")
    async with get_sessionmaker()() as db:
        purchase = await db.get(Purchase, uuid.UUID(pid))
        purchase.flags = ["rows_not_read"]
        purchase.printed_checks = {"unread_rows": [ROW, ROW], "savings_total": "2.70"}
        await db.commit()
    return f"/api/v1/purchases/{pid}"


async def test_each_answer_settles_one_row_and_can_be_taken_back(admin_client, draft):
    async def answer(not_needed: bool) -> list[str]:
        r = await admin_client.post(
            f"{draft}/unread-rows", json={"row": ROW, "not_needed": not_needed}
        )
        assert r.status_code == 200, r.text
        return r.json()["printed_checks"]["rows_not_needed"]

    assert await answer(True) == [ROW]
    assert await answer(True) == [ROW, ROW]
    assert await answer(True) == [ROW, ROW]  # no more than are printed
    assert await answer(False) == [ROW]
    checks = (await admin_client.get(draft)).json()["printed_checks"]
    assert checks["rows_not_needed"] == [ROW] and checks["savings_total"] == "2.70"


async def test_a_row_that_was_not_listed_is_refused(admin_client, draft):
    r = await admin_client.post(f"{draft}/unread-rows", json={"row": "OTHER", "not_needed": True})
    assert r.status_code == 404


async def test_a_saving_added_as_in_the_price_leaves_the_total_matching(admin_client, draft):
    body = {"raw_text": ROW, "line_kind": "discount", "line_total": "1.35", "in_price": True}
    r = await admin_client.post(f"{draft}/lines", json=body)
    assert r.status_code == 201, r.text
    saving = r.json()["lines"][-1]
    assert (saving["line_total"], saving["in_price_amount"]) == ("0.0000", "1.3500")
    assert "total_mismatch" not in r.json()["flags"]


async def test_only_a_saving_can_be_added_as_in_the_price(admin_client, draft):
    body = {"raw_text": ROW, "line_total": "1.35", "in_price": True}
    r = await admin_client.post(f"{draft}/lines", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_saving"
    assert len((await admin_client.get(draft)).json()["lines"]) == 1


def test_an_answer_outlives_a_re_read_only_while_the_row_is_still_unread():
    old = {"rows_not_needed": [ROW, "GONE 1.00"]}
    assert _keep_answers(old, {"unread_rows": [ROW]}) == {
        "unread_rows": [ROW],
        "rows_not_needed": [ROW],
    }
    assert _keep_answers(old, {"unread_rows": []}) == {"unread_rows": []}
    assert _keep_answers(old, None) is None
