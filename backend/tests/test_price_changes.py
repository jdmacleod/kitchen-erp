"""Price changes since last time over the API (20, 2Y-1). Invented data throughout."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from tests.pricebook_helpers import make_location, make_product, shelf
from tests.resolution_helpers import make_receipt_purchase

NOW = datetime.now(UTC).replace(microsecond=0)


async def _buy(client, loc, days_ago: int, *lines: tuple) -> dict:
    """lines: (product, line_total, qty, unit)."""
    body = {
        "vendor_location_id": loc["id"],
        "purchased_at": (NOW - timedelta(days=days_ago)).isoformat(),
        "lines": [
            {"product_id": p["id"], "line_total": total, "qty": qty, "unit": unit}
            for p, total, qty, unit in lines
        ],
    }
    r = await client.post("/api/v1/purchases", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _summary(client) -> dict:
    r = await client.get("/api/v1/price-changes")
    assert r.status_code == 200, r.text
    return r.json()


async def _items(client, **params) -> list[dict]:
    r = await client.get("/api/v1/price-changes/items", params=params)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _counts(body: dict) -> dict:
    return {k: v for k, v in body["counts"].items() if v}


def _no_floats(value) -> None:
    json.loads(json.dumps(value), parse_float=lambda s: (_ for _ in ()).throw(AssertionError(s)))


async def test_nothing_bought_twice(admin_client):
    body = await _summary(admin_client)
    assert _counts(body) == {} and body["total"] is None and body["movers"] == []
    assert body["coverage"] is None
    assert body["period"]["from"] < body["period"]["to"]


async def test_a_repeat_purchase_shows_both_sides_in_the_units_people_read(admin_client):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    other = await make_location(admin_client, "Harbour Foods", "Pier")
    peaches = await make_product(admin_client, "peaches", "Yellow peaches")
    first = await _buy(admin_client, loc, 30, (peaches, "1.50", "1", "lb"))
    second = await _buy(admin_client, other, 2, (peaches, "6.00", "48", "oz"))
    [item] = await _items(admin_client)
    assert item["group"] == "more" and item["same_store"] is False
    assert (item["effect"], item["ratio"]) == ("1.5000", "1.3333")
    assert item["product"]["name"] == "Yellow peaches"
    assert item["product"]["ingredient_name"] == "peaches"
    now, last = item["now"], item["last"]
    assert (now["purchase_id"], last["purchase_id"]) == (second["id"], first["id"])
    assert (now["store_name"], last["store_name"]) == ("Harbour Foods — Pier", "Lantern Market")
    assert (now["qty"], now["unit"], now["paid"]) == ("48", "oz", "6.0000")
    assert (now["unit_price"], now["display_unit"]) == ("2.00", "lb")
    assert (last["unit_price"], last["display_unit"]) == ("1.50", "lb")
    body = await _summary(admin_client)
    assert _counts(body) == {"more": 1}
    # One purchase is far from the thirty a total takes (Y11).
    assert body["total"] is None and body["min_for_totals"] == 30
    assert body["by_store"]["other_store"] == {"more": 1, "same": 0, "less": 0, "effect": None}
    assert body["by_store"]["same_store"]["effect"] is None
    # 6.00 of the 7.50 spent.
    assert body["coverage"] == "0.8000"
    assert [m["id"] for m in body["movers"]] == [item["id"]]
    _no_floats(body)
    _no_floats(item)


async def test_a_chains_branches_are_one_store_when_they_share_prices(admin_client):
    a = await make_location(
        admin_client, "Harbour Foods", "Pier", kind="chain", price_scope="chain"
    )
    b = await make_location(admin_client, "", "Hill", vendor_id=a["vendor"]["id"])
    oats = await make_product(admin_client, "rolled oats", "Rolled oats")
    await _buy(admin_client, a, 9, (oats, "4.00", "1", "each"))
    await _buy(admin_client, b, 1, (oats, "4.40", "1", "each"))
    assert [i["same_store"] for i in await _items(admin_client)] == [True]


async def test_what_is_not_a_purchase_of_it_is_left_out(admin_client, admin):
    """Shelf prices, voided prices, free items, supplies and drafts (Y6)."""
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    oats = await make_product(admin_client, "rolled oats", "Rolled oats")
    await _buy(admin_client, loc, 40, (oats, "4.00", "1", "each"))
    await shelf(admin_client, oats["id"], loc["id"], "9.00")
    await _buy(admin_client, loc, 30, (oats, "0", "1", "each"))
    voided = await _buy(admin_client, loc, 20, (oats, "7.00", "1", "each"))
    prices = await admin_client.get(
        "/api/v1/price-observations", params={"product_id": oats["id"], "limit": 200}
    )
    [wrong] = [o for o in prices.json()["items"] if o["purchase_id"] == voided["id"]]
    r = await admin_client.post(
        f"/api/v1/price-observations/{wrong['id']}/void", json={"reason": "misread"}
    )
    assert r.status_code == 200, r.text
    await make_receipt_purchase(
        admin.id, loc["id"], [{"raw_text": "ROLLED OATS", "line_total": "8.00"}], purchased_at=NOW
    )
    assert await _items(admin_client) == []
    await _buy(admin_client, loc, 1, (oats, "4.40", "1", "each"))
    [item] = await _items(admin_client)
    assert (item["last"]["paid"], item["effect"]) == ("4.0000", "0.4000")


async def test_the_last_purchase_before_the_period_is_still_what_it_is_compared_with(admin_client):
    """All its lines, however far back; the ones before it are in no pair."""
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    oats = await make_product(admin_client, "rolled oats", "Rolled oats")
    flour = await make_product(admin_client, "bread flour", "Bread flour")
    await _buy(admin_client, loc, 500, (oats, "9.00", "1", "lb"))
    await _buy(admin_client, loc, 400, (oats, "4.00", "1", "lb"), (oats, "2.00", "8", "oz"))
    await _buy(admin_client, loc, 1000, (flour, "4.00", "1", "lb"))
    await _buy(admin_client, loc, 1, (oats, "4.40", "1", "lb"), (flour, "4.00", "1", "lb"))
    [item] = await _items(admin_client)
    assert (item["last"]["paid"], item["last"]["qty"]) == ("6.0000", "1.5")
    assert (item["effect"], item["group"]) == ("0.4000", "more")
    assert _counts(await _summary(admin_client)) == {"more": 1, "too_old": 1}


async def test_merged_products_are_one_product(admin_client):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    kept = await make_product(admin_client, "rolled oats", "Rolled oats")
    r = await admin_client.post(
        "/api/v1/products",
        json={
            "ingredient_id": kept["ingredient"]["id"],
            "name": "Oats, rolled",
            "allow_duplicate": True,
        },
    )
    twin = r.json()
    await _buy(admin_client, loc, 9, (twin, "4.00", "1", "each"))
    await _buy(admin_client, loc, 1, (kept, "4.00", "1", "each"))
    assert await _items(admin_client) == []
    r = await admin_client.post(
        f"/api/v1/products/{twin['id']}/merge", json={"survivor_id": kept["id"]}
    )
    assert r.status_code == 200, r.text
    [item] = await _items(admin_client)
    assert item["group"] == "same" and item["product"]["id"] == kept["id"]


async def test_alcohol_is_left_out_and_counted(admin_client):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    wine = await make_product(admin_client, "house red wine", "House red")
    vinegar = await make_product(admin_client, "house red wine vinegar", "House vinegar")
    for days, price in ((9, "4.00"), (1, "5.00")):
        await _buy(
            admin_client, loc, days, (wine, "10.00", "1", "each"), (vinegar, price, "1", "each")
        )
    body = await _summary(admin_client)
    assert _counts(body) == {"more": 1, "alcohol": 2}
    # 5.00 of the 9.00 spent on food; the wine isn't in it.
    assert body["coverage"] == "0.5556"
    assert [i["product"]["name"] for i in await _items(admin_client)] == ["House vinegar"]


async def test_correcting_a_purchase_changes_the_next_answer(admin_client):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    oats = await make_product(admin_client, "rolled oats", "Rolled oats")
    await _buy(admin_client, loc, 9, (oats, "4.00", "1", "each"))
    wrong = await _buy(admin_client, loc, 1, (oats, "44.00", "1", "each"))
    assert _counts(await _summary(admin_client)) == {"check": 1}
    line = {
        "id": wrong["lines"][0]["id"],
        "product_id": oats["id"],
        "line_total": "4.40",
        "qty": "1",
        "unit": "each",
    }
    r = await admin_client.put(
        f"/api/v1/purchases/{wrong['id']}",
        json={
            "vendor_location_id": loc["id"],
            "purchased_at": wrong["purchased_at"],
            "lines": [line],
        },
    )
    assert r.status_code == 200, r.text
    assert _counts(await _summary(admin_client)) == {"more": 1}


async def test_totals_start_at_thirty_and_the_list_adds_up_to_them(admin_client):
    here = await make_location(admin_client, "Lantern Market", "Lantern Market")
    there = await make_location(admin_client, "Harbour Foods", "Pier")
    products = [
        await make_product(admin_client, f"food {word}", f"Food {word}")
        for word in ("alder", "birch", "cedar", "hazel", "maple")
    ]
    prices = ["4.00", "4.40", "3.90", "3.90", "5.00", "4.10", "4.13"]
    for step, price in enumerate(prices[:-1]):
        lines = [(p, price, "1", "each") for p in products]
        await _buy(admin_client, there if step == 3 else here, 70 - step * 10, *lines)
    # Five products bought six times: 25 pairs. Four more make 29, and one more 30.
    await _buy(admin_client, here, 5, *[(p, prices[-1], "1", "each") for p in products[:4]])
    body = await _summary(admin_client)
    assert sum(body["counts"][g] for g in ("more", "same", "less")) == 29
    assert body["total"] is None
    assert body["by_store"]["same_store"]["effect"] is None
    await _buy(admin_client, here, 4, (products[4], prices[-1], "1", "each"))
    body = await _summary(admin_client)
    assert body["total"] == {"effect": "0.6500", "cost_last_time": "126.5000", "percent": "0.51"}
    stores = body["by_store"]
    assert Decimal(stores["same_store"]["effect"]) + Decimal(
        stores["other_store"]["effect"]
    ) == Decimal(body["total"]["effect"])
    assert len(body["movers"]) == 10
    everything = await _items(admin_client, limit=200)
    assert sum(Decimal(i["effect"]) for i in everything) == Decimal("0.65")
    # The list pages without a gap or a repeat, though one receipt holds several rows.
    seen, cursor = [], None
    while True:
        params = {"limit": 7, **({"cursor": cursor} if cursor else {})}
        page = (await admin_client.get("/api/v1/price-changes/items", params=params)).json()
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == [i["id"] for i in everything] and len(seen) == 30
    # The filters list what the numbers count.
    for group in ("more", "same", "less"):
        rows = await _items(admin_client, group=group, limit=200)
        assert len(rows) == body["counts"][group] and {r["group"] for r in rows} == {group}
    away = await _items(admin_client, store="other", limit=200)
    assert len(away) == sum(stores["other_store"][g] for g in ("more", "same", "less"))
    assert (await admin_client.get("/api/v1/price-changes/items?group=too_old")).status_code == 422
    assert (await admin_client.get("/api/v1/price-changes/items?cursor=x")).status_code == 400


async def test_a_sale_is_marked_on_the_side_it_was(admin_client, admin):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    oats = await make_product(admin_client, "rolled oats", "Rolled oats")
    pid = await make_receipt_purchase(
        admin.id,
        loc["id"],
        [
            {"raw_text": "ROLLED OATS", "line_total": "4.00"},
            {"raw_text": "SAVED", "line_kind": "discount", "line_total": "1.00", "parent": 1},
        ],
        purchased_at=NOW - timedelta(days=9),
    )
    lines = (await admin_client.get(f"/api/v1/purchases/{pid}")).json()["lines"]
    item = min(lines, key=lambda x: x["seq"])
    r = await admin_client.post(
        f"/api/v1/purchases/{pid}/lines/{item['id']}/resolve", json={"product_id": oats["id"]}
    )
    assert r.status_code == 200, r.text
    r = await admin_client.post(f"/api/v1/purchases/{pid}/commit")
    assert r.status_code == 200, r.text
    await _buy(admin_client, loc, 1, (oats, "4.00", "1", "each"))
    [change] = await _items(admin_client)
    assert (change["sale_then"], change["sale_now"]) == (True, False)
    assert change["last"]["paid"] == "3.0000"
    assert (await _summary(admin_client))["coverage"] == "0.5714"


async def test_the_trend_counts_eight_quarters(admin_client):
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    oats = await make_product(admin_client, "rolled oats", "Rolled oats")
    # The last pair is over a year back: outside the summary, inside the quarters.
    for days, price in ((460, "4.00"), (450, "4.40"), (3, "4.40"), (1, "3.00")):
        await _buy(admin_client, loc, days, (oats, price, "1", "each"))
    r = await admin_client.get("/api/v1/price-changes/trend")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["quarters"]) == 8 and body["min_for_bar"] == 10
    assert set(body["quarters"][0]) == {"from", "to", "more", "same", "less"}
    totals = [sum(q[g] for q in body["quarters"]) for g in ("more", "same", "less")]
    assert totals == [1, 1, 1]
    assert _counts(await _summary(admin_client)) == {"same": 1, "less": 1}


async def test_signing_in_is_required(client):
    assert (await client.get("/api/v1/price-changes")).status_code == 401
    assert (await client.get("/api/v1/price-changes/items")).status_code == 401
    assert (await client.get("/api/v1/price-changes/trend")).status_code == 401


async def test_last_weeks_biggest_rise(admin_client):
    """22, UI-11: one fact for the week, and the same one all week."""
    loc = await make_location(admin_client, "Lantern Market", "Lantern Market")
    other = await make_location(admin_client, "Harbour Foods", "Pier")
    today = datetime.now(ZoneInfo(get_settings().household_timezone)).date()
    sunday = today.weekday() + 1  # days ago
    path = "/api/v1/price-changes/last-week"

    async def rise() -> str | None:
        r = await admin_client.get(path)
        assert r.status_code == 200, r.text
        assert r.json()["week"] == str(today - timedelta(days=sunday + 6))
        return r.json()["rise"] and r.json()["rise"]["product"]["name"]

    async def buy_twice(name, then, now, *, before=40, ago=sunday + 2, where=loc):
        p = await make_product(admin_client, name, name)
        await _buy(admin_client, loc, ago + before, (p, then, "1", "each"))
        await _buy(admin_client, where, ago, (p, now, "1", "each"))

    assert await rise() is None
    await buy_twice("Cheaper pears", "4.00", "3.00")
    await buy_twice("Pears elsewhere", "4.00", "9.00", where=other)
    await buy_twice("Pears after years", "4.00", "8.00", before=500)
    await buy_twice("Pears the week before", "4.00", "8.00", ago=sunday + 9)
    assert await rise() is None
    await buy_twice("Plums", "2.00", "2.50")
    await buy_twice("Quinces", "2.00", "3.50")
    assert await rise() == "Quinces"


async def test_last_week_needs_signing_in(client):
    assert (await client.get("/api/v1/price-changes/last-week")).status_code == 401
