"""The weekly review's questions (22, UI-11.1 to 11.5, 11.7). Everything is invented."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select, update

from app.catalog import weekly
from app.catalog.proposals import Candidate
from app.catalog.weekly import Question
from app.core.db import get_engine, get_sessionmaker
from app.models import Purchase, PurchaseLine, Recipe, RecipeIngredient, WeeklyQuestion
from app.services import weekly_review
from app.services.proposals import Evidence
from tests.catalog_helpers import seed_units_via_service
from tests.pricebook_helpers import make_location, make_product, shelf
from tests.test_proposals import capture, user

__all__ = ["user"]
API = "/api/v1/weekly-review"
# A Wednesday, noon in the household's timezone.
NOW = datetime(2026, 9, 16, 19, tzinfo=UTC)
LONG_AGO = NOW - timedelta(days=900)

# --- pure -----------------------------------------------------------------------------


def ask(subject: str = "a", **over) -> Question:
    return Question(**{"kind": "pack", "subject": subject, "title": subject,
                       "waiting_since": date(2026, 1, 1), **over})  # fmt: skip


def test_a_week_starts_on_its_monday():
    assert weekly.week_of(date(2026, 9, 14)) == date(2026, 9, 14)
    assert weekly.week_of(date(2026, 9, 20)) == date(2026, 9, 14)
    assert weekly.year_before(date(2028, 2, 29)) == date(2027, 2, 28)


ASKED = date(2026, 9, 16)
EIGHT = ASKED + timedelta(weeks=8)


@pytest.mark.parametrize(
    ("over", "today", "faded"),
    [
        ({}, EIGHT - timedelta(days=1), False),
        ({}, EIGHT, True),
        ({"bought_days": 1}, EIGHT, True),
        ({"bought_days": 2}, EIGHT, False),
        ({"recipes": 1}, EIGHT, False),
        # Bought again after fading: back for another eight weeks.
        ({"last_bought": EIGHT - timedelta(days=1)}, EIGHT, True),
        ({"last_bought": EIGHT}, EIGHT + timedelta(days=55), False),
        ({"last_bought": EIGHT}, EIGHT + timedelta(days=56), True),
    ],
)
def test_when_a_question_fades(over, today, faded):
    assert weekly.faded(ask(**over), ASKED, today) is faded
    assert weekly.faded(ask(**over), None, today) is False


def test_what_helps_most_comes_first():
    often = ask("often", bought_days=2)
    once = ask("once", bought_days=1, settles=3)
    many = ask("many", settles=9)
    older = ask("older", settles=3, waiting_since=date(2025, 1, 1))
    assert weekly.in_order([once, many, often, older]) == [often, many, older, once]


def test_why_it_is_asked():
    assert weekly.why(ask(bought_days=6, recipes=2)) == "Bought on 6 days in the last year"
    assert weekly.why(ask(recipes=1)) == "In 1 recipe"
    assert weekly.why(ask(kind="identify", settles=5)) == "Settles 5 receipt lines"
    assert weekly.why(ask()) is None


# --- with the four pages --------------------------------------------------------------


@pytest.fixture
async def store(admin_client, db_session) -> dict:
    await seed_units_via_service(db_session)
    return await make_location(admin_client, "Juniper Market", "Juniper Market")


async def bought(admin, store, *wordings: str, when: datetime = LONG_AGO, product=None) -> None:
    """One committed purchase whose lines wait, unless they are a product's."""
    async with get_sessionmaker()() as db:
        lines = [
            PurchaseLine(
                seq=i, raw_text=w, raw_text_norm=w, line_kind="item", line_total=Decimal("2.00"),
                resolution="manual" if product else "unmatched", flags=[], suggestions=[],
                product_id=uuid.UUID(product["id"]) if product else None,
            )
            for i, w in enumerate(wordings, start=1)
        ]  # fmt: skip
        db.add(
            Purchase(
                vendor_location_id=uuid.UUID(store["id"]), purchased_at=when, total=Decimal("2.00"),
                status="committed", source="receipt", entered_by=admin.id, flags=[], lines=lines,
            )
        )  # fmt: skip
        await db.commit()


async def look(now: datetime = NOW, **kw) -> weekly_review.Review:
    async with get_sessionmaker()() as db:
        return await weekly_review.review(db, now=now, **kw)


def titles(review: weekly_review.Review) -> list[str]:
    return [a.question.title for a in review.items]


async def answer(wording: str) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(
            update(PurchaseLine)
            .where(PurchaseLine.raw_text_norm == wording)
            .values(resolution="ignored")
        )
        await db.commit()


def names(n: int) -> list[str]:
    return [f"THING {i:02}" for i in range(n)]


async def test_the_week_keeps_its_ten_whatever_is_answered(admin, store):
    """UI-11.1 and UI-11.2."""
    await bought(admin, store, *names(25))
    first = await look()
    assert titles(first) == titles(await look()) == names(10)
    assert (first.week, first.more, first.older) == (date(2026, 9, 14), 15, 0)
    await answer("THING 03")
    async with get_sessionmaker()() as db:
        await weekly_review.skip(db, first.items[0].id, NOW)
    await bought(admin, store, "NEWER", when=NOW)
    left = [n for n in names(10) if n not in ("THING 00", "THING 03")]
    assert titles(await look(NOW + timedelta(days=4))) == left
    # Ten more adds ten, and doesn't bring back the one skipped.
    added = await look(more=True)
    assert len(added.items) == 18
    assert "THING 00" not in titles(added)
    assert len((await look(more=True)).items) == 24
    # The next week asks the skipped one again.
    assert titles(await look(NOW + timedelta(days=5)))[0] == "THING 00"


async def test_a_week_with_nothing_to_ask_looks_again(admin, store):
    empty = await look()
    assert (empty.items, empty.more, empty.older) == ([], 0, 0)
    await bought(admin, store, "THING")
    assert titles(await look()) == ["THING"]


async def test_a_question_fades_and_comes_back_when_bought_again(admin, store):
    """UI-11.4 and UI-11.5."""
    await bought(admin, store, "ONE OFF")
    for days in (0, 20, 41, 55):
        assert titles(await look(NOW + timedelta(days=days))) == ["ONE OFF"]
    after = await look(NOW + timedelta(days=56))
    assert (titles(after), after.more, after.older) == ([], 0, 1)
    # Its own page still has it: it was only left out here.
    await bought(admin, store, "ONE OFF", when=NOW + timedelta(days=60))
    assert titles(await look(NOW + timedelta(days=61))) == ["ONE OFF"]


async def test_one_bought_often_never_fades(admin, store):
    for day in (3, 9):
        await bought(admin, store, "WEEKLY LOAF", when=NOW - timedelta(days=day))
    await look()
    later = await look(NOW + timedelta(weeks=30))
    assert titles(later) == ["WEEKLY LOAF"]
    assert weekly.why(later.items[0].question) == "Bought on 2 days in the last year"


async def test_a_question_answered_and_asked_again_starts_its_eight_weeks_again(admin, store):
    await bought(admin, store, "ONE OFF", "OTHER")
    await look()
    await answer("ONE OFF")
    await look(NOW + timedelta(weeks=1))
    async with get_sessionmaker()() as db:
        await db.execute(update(PurchaseLine).values(resolution="unmatched"))
        await db.commit()
    await look(NOW + timedelta(weeks=2))
    assert titles(await look(NOW + timedelta(weeks=9))) == ["ONE OFF"]


async def test_one_answered_and_back_within_a_week_starts_again_too(admin, store):
    await bought(admin, store, "ONE OFF", "OTHER")
    await look()
    await answer("ONE OFF")
    assert titles(await look(NOW + timedelta(days=2))) == ["OTHER"]
    async with get_sessionmaker()() as db:
        await db.execute(update(PurchaseLine).values(resolution="unmatched"))
        await db.commit()
    assert titles(await look(NOW + timedelta(days=4))) == ["ONE OFF", "OTHER"]
    await look(NOW + timedelta(days=7))
    assert titles(await look(NOW + timedelta(weeks=8))) == ["ONE OFF"]


async def test_the_four_kinds_and_one_question_for_a_clipped_wording(
    admin_client, admin, user, store
):
    await bought(admin, store, "OATS", "RYE", when=NOW - timedelta(days=3))
    await bought(admin, store, "OATS", when=NOW - timedelta(days=9))
    loaf = await make_product(admin_client, "bread", "Lantern loaf")
    await shelf(admin_client, loaf["id"], store["id"], "4.00")
    clip = Evidence([Candidate("title", "Stone-cut oats", "page_data")], listing=None, price=None)
    proposal = (await capture(user, clip)).proposal
    async with get_sessionmaker()() as db:
        await db.execute(
            update(type(proposal))
            .where(type(proposal).id == proposal.id)
            .values(for_vendor_id=uuid.UUID(store["vendor"]["id"]), for_raw_text_norm="OATS")
        )
        recipe = Recipe(
            path="stew.cook", title="Stew", content_hash="0" * 40, status="ok",
            last_indexed_at=NOW, last_seen_at=NOW,
            ingredients=[
                RecipeIngredient(seq=i, raw_name="lantern root", name_norm="lantern root")
                for i in range(3)
            ],
        )  # fmt: skip
        db.add(recipe)
        await db.commit()
    found = {(a.question.kind, a.question.title): a.question for a in (await look()).items}
    assert set(found) == {
        ("proposal", "Stone-cut oats"),  # accepting it identifies OATS too
        ("identify", "RYE"),
        ("pack", "Lantern loaf"),
        ("recipe_name", "lantern root"),
    }
    oats = found[("proposal", "Stone-cut oats")]
    assert (oats.bought_days, oats.settles) == (2, 2)
    assert found[("pack", "Lantern loaf")].subject == loaf["id"]
    root = found[("recipe_name", "lantern root")]
    assert (root.recipes, root.settles) == (1, 3)
    assert found[("identify", "RYE")].where == "Juniper Market"


async def test_the_number_of_queries_does_not_grow(admin, store):
    async def count() -> int:
        seen = 0

        def tick(*_args) -> None:
            nonlocal seen
            seen += 1

        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", tick)
        try:
            await look()
        finally:
            event.remove(engine, "before_cursor_execute", tick)
        return seen

    await bought(admin, store, "THING 00")
    await look()
    one = await count()
    await bought(admin, store, *names(40))
    await look(more=True)
    assert await count() == one


async def test_over_http(admin_client, client, admin, store, db_session):
    await bought(admin, store, *names(12))
    body = (await admin_client.get(API)).json()
    assert (len(body["items"]), body["more"], body["older"]) == (10, 2, 0)
    first = body["items"][0]
    assert first == {
        "id": first["id"],
        "kind": "identify",
        "subject": f"{store['vendor']['id']} THING 00",
        "title": "THING 00",
        "where": "Juniper Market",
        "why": None,
    }
    for _ in range(2):  # skipping twice is one skip
        assert (await admin_client.post(f"{API}/{first['id']}/skip")).status_code == 204
    more = (await admin_client.post(f"{API}/more")).json()
    assert (len(more["items"]), more["more"]) == (11, 0)
    assert (await admin_client.post(f"{API}/{uuid.uuid4()}/skip")).status_code == 404
    assert await db_session.scalar(select(func.count()).select_from(WeeklyQuestion)) == 12
    await db_session.rollback()
