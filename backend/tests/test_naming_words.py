"""The naming pass's suggested name from learned words, and undoing one (#384)."""

from __future__ import annotations

import uuid

from app.services import line_words, resolution
from tests.catalog_helpers import make_ingredient, make_product, seed_units_via_service
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase


async def _waiting(client, admin, db_session, raw_texts: list[str]) -> dict:
    loc = await make_location(client, "Quayside Grocer", "Quayside Grocer North")
    lines = [{"raw_text": t, "line_total": "4.10"} for t in raw_texts]
    pid = await make_receipt_purchase(admin.id, loc["id"], lines)
    await resolution.resolve_purchase(db_session, uuid.UUID(pid))
    r = await client.post(f"/api/v1/purchases/{pid}/commit")
    assert r.status_code == 200, r.text
    return loc


async def _rows(client) -> dict:
    r = await client.get("/api/v1/to-identify/naming")
    assert r.status_code == 200, r.text
    return {row["raw_text_norm"]: row for row in r.json()["items"]}


async def test_learned_words_fill_the_name_and_an_undo_is_forgotten(
    admin_client, admin, db_session
):
    await seed_units_via_service(db_session)
    loc = await _waiting(admin_client, admin, db_session, ["SKYR QPRT 3.10", "QPRT BAR 2.10"])
    vendor = uuid.UUID(loc["vendor"]["id"])
    # "qprt" is no catalog word: only what this vendor taught can name it.
    await line_words.learn(db_session, vendor, "QPRT", "Quaport")
    await db_session.commit()
    rows = await _rows(admin_client)
    assert rows["SKYR QPRT"]["name"] == "Skyr quaport"
    assert rows["SKYR QPRT"]["name_changes"] == [
        {"index": 1, "printed": "qprt", "shown": "quaport", "source": "learned"}
    ]
    body = {
        "rows": [
            {"vendor_id": str(vendor), "raw_text_norm": "SKYR QPRT", "name": "Skyr qprt",
             "ingredient": {"name": "skyr", "category": "dairy"},
             "forget_words": [{"word": "qprt", "expansion": "quaport"}]},
        ]
    }  # fmt: skip
    r = await admin_client.post("/api/v1/to-identify/name-products", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["results"][0]["error"] is None
    # Undone at the vendor and anywhere: the other line keeps its printed word.
    assert (await _rows(admin_client))["QPRT BAR"]["name_changes"] == []


async def test_completions_offer_learned_words_first_then_the_vocabulary(
    admin_client, admin, db_session
):
    await seed_units_via_service(db_session)
    loc = await _waiting(admin_client, admin, db_session, ["QPRT BAR 2.10"])
    vendor = uuid.UUID(loc["vendor"]["id"])
    await line_words.learn(db_session, vendor, "QPRT", "Quaport")
    await db_session.commit()
    r = await admin_client.get(
        "/api/v1/to-identify/naming/words", params={"vendor_id": str(vendor), "prefix": "qu"}
    )
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert items[0] == {"word": "quaport", "source": "learned"}
    # The standard list's words follow, shortest first ("quinoa" is on it).
    assert {"word": "quinoa", "source": "vocabulary"} in items[1:]
    one = await admin_client.get(
        "/api/v1/to-identify/naming/words", params={"vendor_id": str(vendor), "prefix": "q"}
    )
    assert one.json()["items"] == []  # one letter completes too much


async def test_a_row_is_confident_only_when_every_field_came_from_a_sure_source(
    admin_client, admin, db_session
):
    await seed_units_via_service(db_session)
    await _waiting(admin_client, admin, db_session, ["WHOLE MILK 3.10", "QPRT MILK 2.10"])
    rows = await _rows(admin_client)
    assert rows["WHOLE MILK"]["confident"] is True
    assert rows["WHOLE MILK"]["latest_at"] is not None
    # "qprt" is read by nothing: the name isn't sure, whatever the ingredient.
    assert rows["QPRT MILK"]["confident"] is False


async def test_a_name_saying_no_more_than_its_ingredient_is_not_a_confident_tick(
    admin_client, admin, db_session
):
    """ "Tick 3 confident rows" offered a row named only "Milk", which could be any of
    several products under milk, so the tick chose one on the person's behalf (#593)."""
    await seed_units_via_service(db_session)
    await _waiting(admin_client, admin, db_session, ["MILK 3.10", "WHOLE MILK 3.40"])

    rows = await _rows(admin_client)

    # Both read cleanly and name the same ingredient outright, so the checks that
    # were there before pass for each.
    assert rows["MILK"]["ingredient"]["name"] == "milk"
    assert rows["WHOLE MILK"]["ingredient"]["name"] == "milk"
    # Only the one that says something the ingredient does not is a safe tick.
    assert rows["MILK"]["confident"] is False
    assert rows["WHOLE MILK"]["confident"] is True


async def test_a_row_is_not_confident_when_its_ingredient_already_stocks_that_brand(
    admin_client, admin, db_session
):
    """Which of a brand's products the line means is the question being asked, so it
    is not an answer to tick in bulk (#593)."""
    await seed_units_via_service(db_session)
    yogurt = await make_ingredient(admin_client, "greek yogurt")
    await make_product(admin_client, yogurt["id"], "Greek yogurt plain", brand="Harbor Light")
    loc = await make_location(admin_client, "Quayside Grocer", "Quayside Grocer North")
    lines = [
        {"raw_text": "HARBOR LIGHT GREEK YOGURT PLAIN 3.10", "line_total": "3.10"},
        # The control: the same wording without the brand, which stays confident.
        {"raw_text": "GREEK YOGURT PLAIN 3.40", "line_total": "3.40"},
    ]
    pid = await make_receipt_purchase(admin.id, loc["id"], lines)
    await resolution.resolve_purchase(db_session, uuid.UUID(pid))
    assert (await admin_client.post(f"/api/v1/purchases/{pid}/commit")).status_code == 200

    rows = await _rows(admin_client)
    branded = rows["HARBOR LIGHT GREEK YOGURT PLAIN"]
    plain = rows["GREEK YOGURT PLAIN"]

    assert branded["brand"] == "Harbor Light"
    assert [c["name"] for c in branded["candidates"]] == ["Greek yogurt plain"]
    assert branded["confident"] is False
    # The control proves it is the brand doing the work, not the wording: if this
    # is also False, the name itself was never a confident row to begin with.
    assert plain["confident"] is True


async def test_a_trailing_till_flag_and_a_store_prefix_stay_out_of_the_name(
    admin_client, admin, db_session
):
    await seed_units_via_service(db_session)
    r = await admin_client.post(
        "/api/v1/ingredients", json={"name": "fennel", "category": "produce"}
    )
    assert r.status_code == 201, r.text
    await _waiting(admin_client, admin, db_session, ["HILLTOP SKYR NP 3.10", "Q-FENNEL BULB 2.10"])
    rows = await _rows(admin_client)
    # "NP" is a till flag, never a word of the name.
    assert rows["HILLTOP SKYR NP"]["name"].lower().split()[-1] == "skyr"
    # The store's one-letter prefix is left off, as a change the person can undo.
    fennel = rows["Q-FENNEL BULB"]
    assert fennel["name"] == "Fennel bulb"
    assert fennel["name_changes"][0] == {
        "index": 0,
        "printed": "Q-FENNEL",
        "shown": "fennel",
        "source": "store_prefix",
    }
