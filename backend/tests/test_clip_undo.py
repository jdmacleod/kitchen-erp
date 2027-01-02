"""Undo for the match a clipped page made with receipt lines (#684)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select, update

from app.models import PriceObservationVoid, ProductProposal, PurchaseLine, ReceiptAlias
from app.services import identify_queue, line_words
from tests import geo_helpers as gh
from tests import test_page_captures as captures
from tests.test_clip_for_lines import OATS, _committed, _groups, _setup
from tests.test_page_captures import page

no_network = gh.no_network
media_root = captures.media_root
API = "/api/v1"


async def _accept(client, store, norm: str = OATS) -> dict:
    """A clip for the store's lines, accepted as a new product."""
    for_lines = {"vendor_id": store["vendor"]["id"], "raw_text_norm": norm}
    r = await client.post(f"{API}/product-captures", json=page(for_lines=for_lines))
    assert r.status_code == 201, r.text
    oats = await client.post(f"{API}/ingredients", json={"name": "Oats", "category": "pantry"})
    accepted = await client.post(
        f"{API}/product-proposals/{r.json()['id']}/accept",
        json={"action": "new", "ingredient_id": oats.json()["id"]},
    )
    assert accepted.status_code == 200, accepted.text
    return accepted.json()


async def _undo(client, proposal: dict):
    return await client.post(f"{API}/product-proposals/{proposal['id']}/undo-match")


async def _prices(client, product_id: str) -> list[dict]:
    r = await client.get(f"{API}/price-observations", params={"product_id": product_id})
    assert r.status_code == 200, r.text
    return [o for o in r.json()["items"] if not o.get("void")]


async def _offered(client, product_id: str) -> list[dict]:
    return (await client.get(f"{API}/products/{product_id}/clip-matches")).json()["items"]


async def test_undo_returns_the_lines_voids_their_prices_and_forgets_the_wording(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    done = await _accept(admin_client, store)
    product_id = done["result"]["product_id"]
    assert len(await _prices(admin_client, product_id)) == 2
    # A receipt read later takes the wording it taught, and goes back with the rest.
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": f"{OATS} 3.59", "line_total": "3.59"},
    ])  # fmt: skip
    assert await _offered(admin_client, product_id) == [
        {"proposal_id": done["id"], "vendor_name": "Juniper Market", "raw_text_norm": OATS,
         "lines": 3},
    ]  # fmt: skip

    r = await _undo(admin_client, done)
    assert (r.status_code, r.json()) == (200, {"lines": 3})
    assert (await _groups(admin_client))[("Juniper Market", OATS)]["line_count"] == 3
    assert await _prices(admin_client, product_id) == []
    reasons = set((await db_session.scalars(select(PriceObservationVoid.reason))).all())
    await db_session.rollback()
    assert reasons == {"clip match undone"}
    assert await _offered(admin_client, product_id) == []
    # The product stays, and the page still says what became of its lines.
    assert (await admin_client.get(f"{API}/products/{product_id}")).json()["active"] is True
    proposal = (await admin_client.get(f"{API}/product-proposals/{done['id']}")).json()
    assert proposal["for_lines"]["waiting"] == 3

    # A new receipt with that wording waits like the others.
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": f"{OATS} 3.69", "line_total": "3.69"},
    ])  # fmt: skip
    assert (await _groups(admin_client))[("Juniper Market", OATS)]["line_count"] == 4
    again = await _undo(admin_client, done)
    assert (again.status_code, again.json()["error"]["code"]) == (409, "already_undone")


async def test_undo_leaves_a_line_pointed_elsewhere_since(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    done = await _accept(admin_client, store)
    flour = await admin_client.post(f"{API}/products", json={
        "ingredient_id": (await admin_client.post(f"{API}/ingredients", json={
            "name": "Flour", "category": "pantry"})).json()["id"],
        "name": "Mill flour", "kind": "branded"})  # fmt: skip
    assert flour.status_code == 201, flour.text
    moved = done["result"]["identified_line_ids"][0]
    found = await admin_client.get(f"{API}/purchases", params={"limit": 50})
    purchase_id = None
    for p in found.json()["items"]:
        detail = (await admin_client.get(f"{API}/purchases/{p['id']}")).json()
        if any(line["id"] == moved for line in detail["lines"]):
            purchase_id = p["id"]
    r = await admin_client.post(
        f"{API}/purchases/{purchase_id}/lines/{moved}/resolve",
        json={"product_id": flour.json()["id"]},
    )
    assert r.status_code == 200, r.text

    assert (await _undo(admin_client, done)).json() == {"lines": 1}
    line = next(
        ln
        for ln in (await admin_client.get(f"{API}/purchases/{purchase_id}")).json()["lines"]
        if ln["id"] == moved
    )
    assert line["product"]["id"] == flour.json()["id"]
    assert len(await _prices(admin_client, flour.json()["id"])) == 1
    # The person gave the wording its new meaning, so it is kept.
    alias = await db_session.scalar(select(ReceiptAlias).where(ReceiptAlias.raw_text_norm == OATS))
    assert str(alias.product_id) == flour.json()["id"]


async def test_undo_leaves_lines_the_wording_matched_before_the_clip(
    admin_client, admin, db_session, no_network
):
    """It meant this product once, then nothing, and the clip taught it again."""
    store, _ = await _setup(admin_client, admin, db_session)
    line = [{"raw_text": f"{OATS} 3.59", "line_total": "3.59"}]
    first = await _accept(admin_client, store)
    product_id = first["result"]["product_id"]
    await _committed(admin_client, admin, db_session, store, line)  # matched by the wording
    await db_session.execute(delete(ReceiptAlias).where(ReceiptAlias.raw_text_norm == OATS))
    await db_session.commit()
    await _committed(admin_client, admin, db_session, store, line)  # so this one waits

    for_lines = {"vendor_id": store["vendor"]["id"], "raw_text_norm": OATS}
    r = await admin_client.post(f"{API}/product-captures", json=page(for_lines=for_lines))
    again = await admin_client.post(
        f"{API}/product-proposals/{r.json()['id']}/accept",
        json={"action": "update", "product_id": product_id},
    )
    assert again.status_code == 200, again.text
    await _committed(admin_client, admin, db_session, store, line)  # read since, so the clip's
    assert (await _undo(admin_client, again.json())).json() == {"lines": 2}
    assert len(await _prices(admin_client, product_id)) == 3


async def test_a_match_that_stops_halfway_can_be_undone(
    admin_client, admin, db_session, no_network, monkeypatch
):
    store, _ = await _setup(admin_client, admin, db_session)
    calls = 0

    async def second_fails(*args, **kw):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("stopped")
        return await decide(*args, **kw)

    decide = identify_queue.decide_line
    monkeypatch.setattr(identify_queue, "decide_line", second_fails)
    with pytest.raises(RuntimeError, match="stopped"):
        await _accept(admin_client, store)
    monkeypatch.undo()
    row = await db_session.scalar(select(ProductProposal))
    proposal_id, product_id = str(row.id), str(row.product_id)
    await db_session.rollback()
    assert len(await _prices(admin_client, product_id)) == 1
    assert (await _undo(admin_client, {"id": proposal_id})).json() == {"lines": 1}
    assert await _prices(admin_client, product_id) == []
    assert (await _groups(admin_client))[("Juniper Market", OATS)]["line_count"] == 2


async def test_undo_forgets_the_words_it_taught(admin_client, admin, db_session, no_network):
    store, _ = await _setup(admin_client, admin, db_session)
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": "RLLD THINGS 1.00", "line_total": "1.00"},
    ])  # fmt: skip
    vendor_id = uuid.UUID(store["vendor"]["id"])
    done = await _accept(admin_client, store, "RLLD THINGS")
    assert "rlld" in await line_words.expansions(db_session, vendor_id)
    await db_session.rollback()
    assert (await _undo(admin_client, done)).status_code == 200
    db_session.expire_all()
    assert "rlld" not in await line_words.expansions(db_session, vendor_id)


async def test_wording_that_meant_something_before_gets_its_meaning_back(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    group = {"vendor_id": store["vendor"]["id"], "raw_text_norm": OATS}
    # "Just this line": the wording is learned as ignored, and the other line waits on.
    first = (await _groups(admin_client))[("Juniper Market", OATS)]["lines"][0]["line_id"]
    r = await admin_client.post(
        f"{API}/to-identify/apply", json={**group, "ignore": True, "line_ids": [first]}
    )
    assert r.json()["applied"] == 1
    done = await _accept(admin_client, store)
    assert done["result"]["identified_lines"] == 1
    assert (await _undo(admin_client, done)).json() == {"lines": 1}
    db_session.expire_all()
    alias = await db_session.scalar(select(ReceiptAlias).where(ReceiptAlias.raw_text_norm == OATS))
    assert (alias.disposition, alias.product_id, alias.confirmed_count) == ("ignore", None, 1)
    await db_session.rollback()
    # It doesn't claim the line that went back.
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": f"{OATS} 3.59", "line_total": "3.59"},
    ])  # fmt: skip
    assert (await _groups(admin_client))[("Juniper Market", OATS)]["line_count"] == 1


async def test_a_match_accepted_before_lines_were_recorded_can_be_undone(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    done = await _accept(admin_client, store)
    row = await db_session.get(ProductProposal, uuid.UUID(done["id"]))
    row.result = {"product_id": done["result"]["product_id"], "identified_lines": 2}
    await db_session.commit()
    assert [m["lines"] for m in await _offered(admin_client, done["result"]["product_id"])] == [2]
    assert (await _undo(admin_client, done)).json() == {"lines": 2}


async def test_a_clip_without_lines_has_nothing_to_undo(
    admin_client, admin, db_session, no_network
):
    await _setup(admin_client, admin, db_session)
    plain = (await admin_client.post(f"{API}/product-captures", json=page())).json()
    r = await _undo(admin_client, plain)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "nothing_to_undo")


async def test_undo_follows_the_product_into_a_merge(admin_client, admin, db_session, no_network):
    store, _ = await _setup(admin_client, admin, db_session)
    done = await _accept(admin_client, store)
    lost = done["result"]["product_id"]
    loser = (await admin_client.get(f"{API}/products/{lost}")).json()
    kept = await admin_client.post(f"{API}/products", json={
        "ingredient_id": loser["ingredient"]["id"],
        "name": "Porridge oats", "kind": "branded"})  # fmt: skip
    kept_id = kept.json()["id"]
    r = await admin_client.post(f"{API}/products/{lost}/merge", json={"survivor_id": kept_id})
    assert r.status_code == 200, r.text
    assert [m["lines"] for m in await _offered(admin_client, kept_id)] == [2]
    assert (await _undo(admin_client, done)).json() == {"lines": 2}
    assert await _prices(admin_client, kept_id) == []
    assert ("Juniper Market", OATS) in await _groups(admin_client)


async def test_lines_printing_the_clips_barcode_can_be_undone(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    gtin = "0036000291452"
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": f"RLLD THINGS {gtin} 1.00", "line_total": "1.00"},
    ])  # fmt: skip
    groups = await _groups(admin_client)
    norm = next(n for _, n in groups if n.startswith("RLLD THINGS"))
    data = {"@type": "Product", "name": "Rolled Things", "gtin13": gtin}
    for_lines = {"vendor_id": store["vendor"]["id"], "raw_text_norm": norm}
    clip = await admin_client.post(
        f"{API}/product-captures",
        json=page(for_lines=for_lines, structured_data=[json.dumps(data)]),
    )
    oats = await admin_client.post(f"{API}/ingredients", json={"name": "Oats", "category": "x"})
    r = await admin_client.post(
        f"{API}/product-proposals/{clip.json()['id']}/accept",
        json={"action": "new", "ingredient_id": oats.json()["id"]},
    )
    assert r.json()["result"]["identified_lines"] == 1, r.text
    assert (await _undo(admin_client, r.json())).json() == {"lines": 1}
    assert ("Juniper Market", norm) in await _groups(admin_client)


async def test_undo_forgets_what_was_taught_even_after_a_new_name(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": "RLLD THINGS 1.00", "line_total": "1.00"},
    ])  # fmt: skip
    vendor_id = uuid.UUID(store["vendor"]["id"])
    done = await _accept(admin_client, store, "RLLD THINGS")
    product = f"{API}/products/{done['result']['product_id']}"
    r = await admin_client.patch(product, json={"name": "Porridge"})
    assert r.status_code == 200, r.text
    assert (await _undo(admin_client, done)).status_code == 200
    db_session.expire_all()
    assert "rlld" not in await line_words.expansions(db_session, vendor_id)
    await db_session.rollback()


async def test_an_earlier_meaning_follows_a_merge(admin_client, admin, db_session, no_network):
    store, _ = await _setup(admin_client, admin, db_session)
    oats = await admin_client.post(f"{API}/ingredients", json={"name": "Porridge", "category": "x"})
    made = {"ingredient_id": oats.json()["id"], "kind": "branded"}
    first, second = [
        await admin_client.post(f"{API}/products", json={**made, "name": n})
        for n in ("Mill porridge", "Barn flakes")
    ]
    assert (first.status_code, second.status_code) == (201, 201), first.text + second.text
    first, second = first.json()["id"], second.json()["id"]
    group = {"vendor_id": store["vendor"]["id"], "raw_text_norm": OATS}
    line = (await _groups(admin_client))[("Juniper Market", OATS)]["lines"][0]["line_id"]
    await admin_client.post(
        f"{API}/to-identify/apply", json={**group, "product_id": first, "line_ids": [line]}
    )
    done = await _accept(admin_client, store)
    r = await admin_client.post(f"{API}/products/{first}/merge", json={"survivor_id": second})
    assert r.status_code == 200, r.text
    assert (await _undo(admin_client, done)).json() == {"lines": 1}
    db_session.expire_all()
    alias = await db_session.scalar(select(ReceiptAlias).where(ReceiptAlias.raw_text_norm == OATS))
    assert str(alias.product_id) == second  # not the retired one
    await db_session.rollback()
    assert len(await _prices(admin_client, second)) == 1  # the earlier match is untouched


async def test_wording_can_be_forgotten_after_its_lines_are_removed(
    admin_client, admin, db_session, no_network
):
    store, _ = await _setup(admin_client, admin, db_session)
    done = await _accept(admin_client, store)
    product_id = done["result"]["product_id"]
    gone = {"removed_at": datetime.now(UTC), "removed_by": admin.id}
    await db_session.execute(
        update(PurchaseLine).where(PurchaseLine.raw_text_norm == OATS).values(**gone)
    )
    await db_session.commit()
    assert [m["lines"] for m in await _offered(admin_client, product_id)] == [0]
    assert (await _undo(admin_client, done)).json() == {"lines": 0}
    assert await _offered(admin_client, product_id) == []
    await _committed(admin_client, admin, db_session, store, [
        {"raw_text": f"{OATS} 3.59", "line_total": "3.59"},
    ])  # fmt: skip
    assert (await _groups(admin_client))[("Juniper Market", OATS)]["line_count"] == 1
