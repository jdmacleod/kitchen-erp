"""Review's suggestions name the product as it is now (04, 2D; #590). All data invented."""

import uuid

from sqlalchemy import event, select, update

from app.models import PurchaseLine
from app.services import suggestion_products
from tests.pricebook_helpers import make_location, make_product
from tests.resolution_helpers import make_receipt_purchase


def hint(product_id: str | None, label: str, kind: str = "fuzzy", **more) -> dict:
    return {
        "kind": kind,
        "product_id": product_id,
        "ignore": product_id is None,
        "label": label,
        "score": "0.800",
        **more,
    }


async def draft(client, admin, db, *lines: list[dict]) -> str:
    """A draft whose lines already hold these suggestions, as an earlier parse left them."""
    loc = await make_location(client, "Corner Grocer", "Corner Grocer")
    texts = [{"raw_text": f"ITEM {i}", "line_total": "3.99"} for i in range(len(lines))]
    pid = await make_receipt_purchase(admin.id, loc["id"], texts)
    for seq, suggestions in enumerate(lines, start=1):
        await db.execute(
            update(PurchaseLine)
            .where(PurchaseLine.purchase_id == uuid.UUID(pid), PurchaseLine.seq == seq)
            .values(suggestions=suggestions)
        )
    await db.commit()
    return pid


async def offered(client, pid: str) -> list[list[dict]]:
    body = (await client.get(f"/api/v1/purchases/{pid}")).json()
    return [line["suggestions"] for line in sorted(body["lines"], key=lambda x: x["seq"])]


async def test_a_learned_wording_carries_its_product_as_it_is_now(admin_client, admin, db_session):
    flour = await make_product(
        admin_client, "Flour", "Bred flour", brand="Riverbend", pack_qty="2", pack_unit="kg"
    )
    pid = await draft(admin_client, admin, db_session, [hint(flour["id"], "RVRBND BRD FLR")])
    # Renamed after the receipt was read.
    r = await admin_client.patch(f"/api/v1/products/{flour['id']}", json={"name": "Bread flour"})
    assert r.status_code == 200, r.text

    [[s]] = await offered(admin_client, pid)
    assert s["label"] == "RVRBND BRD FLR"
    product = s["product"]
    assert (product["id"], product["name"]) == (flour["id"], "Bread flour")
    assert product["brand"] == "Riverbend" and product["pack_unit"] == "kg"
    assert isinstance(product["pack_qty"], str)


async def test_each_choice_is_offered_once(admin_client, admin, db_session):
    flour = await make_product(admin_client, "Flour", "Bread flour")
    rye = await make_product(admin_client, "Rye", "Rye flour")
    pid = await draft(
        admin_client,
        admin,
        db_session,
        [
            hint(flour["id"], "BRD FLR"),
            hint(flour["id"], "BREAD FLR"),
            hint(rye["id"], "RYE FLR"),
            hint(None, "BAG FEE"),
            hint(None, "BAG FEES"),
            hint(None, "FOIL", ignore=False, supply_category="wraps"),
        ],
    )
    [found] = await offered(admin_client, pid)
    assert [s["label"] for s in found] == ["BRD FLR", "RYE FLR", "BAG FEE", "FOIL"]


async def test_a_product_that_is_gone_is_not_offered(admin_client, admin, db_session):
    rye = await make_product(admin_client, "Rye", "Rye flour")
    gone = hint(str(uuid.uuid4()), "OLD FLR")
    pid = await draft(admin_client, admin, db_session, [gone, hint(rye["id"], "RYE FLR")])
    [found] = await offered(admin_client, pid)
    assert [s["label"] for s in found] == ["RYE FLR"]


async def test_products_cost_one_query_however_many_lines(admin_client, admin, db_session):
    products = [await make_product(admin_client, f"Flour {n}", f"Flour {n}") for n in "abcd"]
    pid = await draft(
        admin_client, admin, db_session, *[[hint(p["id"], p["name"])] for p in products]
    )
    stmt = select(PurchaseLine).where(PurchaseLine.purchase_id == uuid.UUID(pid))
    lines = list(await db_session.scalars(stmt))
    asked: list[str] = []
    bind = (await db_session.connection()).sync_connection

    def note(conn, cursor, statement, *_):
        asked.append(statement)

    event.listen(bind, "before_cursor_execute", note)
    try:
        found = await suggestion_products.for_lines(db_session, lines)
        assert len(found) == 4 and len(asked) == 1
        assert await suggestion_products.for_lines(db_session, []) == {} and len(asked) == 1
    finally:
        event.remove(bind, "before_cursor_execute", note)
