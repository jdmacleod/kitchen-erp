"""The "probably at home" guess and the test of it (21, 5A; #680). All data invented."""

from __future__ import annotations

import asyncio
import random
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import text
from typer.testing import CliRunner

from app.catalog.at_home import STATES, Bought, Guess, guess
from app.cli import cli
from app.core.db import dispose_engine, get_sessionmaker
from app.models.geo import HomeBase
from app.services import at_home_trial as trial
from tests.catalog_helpers import make_ingredient, make_product
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase

TODAY = date(2027, 4, 10)
MARCH = [Bought(date(2027, 3, d)) for d in (1, 15, 29)]


def seeded(n: int) -> random.Random:
    return random.Random(n)  # noqa: S311  the same sheet every run


# --- the guess ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("today", "state"),
    [
        (date(2027, 4, 10), "probably"),
        (date(2027, 4, 12), "probably"),  # the 14th day, the usual gap itself
        (date(2027, 4, 13), "maybe"),
        (date(2027, 4, 20), "maybe"),
        (date(2027, 4, 26), "maybe"),  # twice the gap
        (date(2027, 4, 27), "unlikely"),
        (date(2027, 4, 30), "unlikely"),
    ],
)
def test_what_is_bought_regularly_fades_by_its_usual_gap(today: date, state: str):
    found = guess(MARCH, today)
    assert found.state == state
    assert found.reason.startswith("Bought about every 14 days; last bought ")


@pytest.mark.parametrize(
    ("age", "state"),
    [(0, "probably"), (30, "probably"), (31, "maybe"), (60, "maybe"), (61, "unlikely")],
)
def test_what_is_bought_rarely_fades_by_its_keep_time(age: int, state: str):
    day = TODAY - timedelta(days=age)
    assert guess([Bought(day, day + timedelta(days=60))], TODAY).state == state


def test_two_purchases_on_one_day_are_one_day_of_buying():
    day = date(2027, 4, 1)
    twice = [Bought(day), Bought(day), Bought(date(2027, 3, 1))]
    assert guess(twice, TODAY).state == "unknown"  # two days, and no keep time


def test_days_over_a_year_ago_do_not_say_how_often_it_is_bought():
    old = [Bought(TODAY - timedelta(days=n)) for n in (400, 390, 380)]
    assert guess(old, TODAY).state == "unknown"


def test_past_its_best_by_in_the_fridge_is_at_most_maybe():
    def bought(in_fridge: bool) -> list[Bought]:
        return [*MARCH[:2], Bought(date(2027, 3, 29), date(2027, 4, 5), in_fridge)]

    assert guess(bought(False), TODAY).state == "probably"
    found = guess(bought(True), TODAY)
    assert found.state == "maybe" and "best-by" in found.reason
    # On the day itself it is not past yet.
    assert guess(bought(True), date(2027, 4, 5)).state == "probably"


def test_equal_dates_on_one_day_go_by_what_keeps_outside_the_fridge():
    last = [Bought(date(2027, 3, 29), date(2027, 4, 5), fridge) for fridge in (True, False)]
    for order in (last, last[::-1]):
        assert guess([*MARCH[:2], *order], TODAY).state == "probably"


def test_a_purchase_after_today_says_nothing():
    assert guess([Bought(TODAY + timedelta(days=1))], TODAY).state == "unknown"


purchases = st.lists(
    st.builds(
        Bought,
        st.dates(date(2026, 1, 1), date(2027, 4, 10)) | st.sampled_from([b.day for b in MARCH]),
        st.none() | st.dates(date(2026, 1, 1), date(2029, 1, 1)) | st.just(date(2027, 4, 5)),
        st.booleans(),
    ),
    min_size=1,
    max_size=8,
)


@given(purchases, st.randoms(use_true_random=False), st.integers(0, 300), st.integers(0, 300))
def test_the_order_is_nothing_and_a_guess_only_fades(bought, rng, sooner: int, later: int):
    mixed = list(bought)
    rng.shuffle(mixed)
    assert guess(mixed, TODAY) == guess(bought, TODAY)
    # A day still inside the year for every purchase, so the usual gap stays the same.
    recent = [b for b in bought if b.day > TODAY - timedelta(days=60)]
    if recent:
        first, second = sorted((sooner, later))
        before = guess(recent, TODAY + timedelta(days=first)).state
        after = guess(recent, TODAY + timedelta(days=second)).state
        assert STATES.index(before) <= STATES.index(after)


# --- the kitchen's purchases --------------------------------------------------------


async def kitchen(conn: asyncpg.Connection, name: str) -> uuid.UUID:
    place = await conn.fetchval("SELECT id FROM place LIMIT 1")
    return await conn.fetchval(
        "INSERT INTO home_base (id, name, place_id, created_at, updated_at)"
        " VALUES (gen_random_uuid(), $1, $2, now(), now()) RETURNING id",
        name,
        place,
    )


async def test_it_counts_what_came_home_to_this_kitchen(admin_client, admin, owner_conn):
    shops = {
        n: await make_location(admin_client, n, n) for n in ("Harbor Grocer", "Quay Foods", "Stray")
    }
    here = await kitchen(owner_conn, "Main")
    there = await kitchen(owner_conn, "Cabin")
    for shop, home in (("Harbor Grocer", here), ("Quay Foods", there)):
        await owner_conn.execute(
            "UPDATE vendor_location SET home_base_id = $1 WHERE id = $2",
            home,
            uuid.UUID(shops[shop]["id"]),
        )
    products = {}
    for name in ("plum jam", "rye", "kelp", "leek", "quince", "sorrel"):
        made = await make_ingredient(admin_client, name)
        await owner_conn.execute(
            "UPDATE ingredient SET keep_room_days = 60, keep_fridge_days = NULL,"
            " perishability = 'shelf_months' WHERE id = $1",
            uuid.UUID(made["id"]),
        )
        products[name] = await make_product(admin_client, made["id"], name)

    async def buy(
        name: str, shop: str = "Harbor Grocer", status: str = "committed", **set_
    ) -> None:
        pid = uuid.UUID(
            await make_receipt_purchase(
                admin.id,
                shops[shop]["id"],
                [{"raw_text": name, "line_total": "3.00"}],
                purchased_at=datetime(2027, 4, 1, 18, tzinfo=UTC),
            )
        )
        values = {
            "product_id": uuid.UUID(products[name]["id"]),
            "best_by": date(2027, 5, 31),
            "best_by_source": "inferred",
            "stored_in": "room",
        } | set_
        sets = ", ".join(f"{column} = ${n}" for n, column in enumerate(values, start=2))
        await owner_conn.execute(
            f"UPDATE purchase_line SET {sets} WHERE purchase_id = $1",
            pid,
            *values.values(),
        )
        await owner_conn.execute(
            "UPDATE purchase SET status = $2::text,"
            " voided_at = CASE WHEN $2::text = 'voided' THEN now() END,"
            " voided_by = CASE WHEN $2::text = 'voided' THEN $3::uuid END WHERE id = $1",
            pid,
            status,
            admin.id,
        )

    await buy("plum jam")
    await buy("rye", shop="Quay Foods")
    await buy("kelp", shop="Stray")
    await buy("leek", status="draft")
    await buy("quince", status="voided")
    await buy("sorrel", removed_at=datetime.now(UTC), removed_by=admin.id)

    async with get_sessionmaker()() as db:
        found = await trial.guess_all(db, here, TODAY)
        assert await db.scalar(text("SHOW transaction_read_only")) == "on"
        await db.rollback()
        other = await trial.guess_all(db, there, TODAY)
    assert found.guesses["plum jam"].state == "probably"
    assert found.guesses["plum jam"].reason == "Keeps about 60 days; last bought 9 days ago"
    assert found.guesses["rye"].state == found.guesses["kelp"].state == "unknown"
    assert set(found.guesses) == {"plum jam", "rye", "kelp"}
    assert (found.in_review, found.no_kitchen) == (1, 1)
    assert (other.guesses["rye"].state, other.guesses["plum jam"].state) == ("probably", "unknown")


async def test_the_command_writes_a_sheet(admin_client, admin, owner_conn, tmp_path: Path):
    async def run(*args: str):
        await dispose_engine()  # the command runs in its own event loop
        return await asyncio.to_thread(CliRunner().invoke, cli, ["at-home", *args])

    shop = await make_location(admin_client, "Harbor Grocer", "Harbor Grocer")
    made = await make_ingredient(admin_client, "plum jam")
    product = await make_product(admin_client, made["id"], "plum jam")
    args = ("sheet", "--folder", str(tmp_path))
    result = await run(*args)
    assert result.exit_code == 1 and "No kitchen is set up yet" in result.output
    await kitchen(owner_conn, "Main")
    # Never bought and in no recipe, so there is nothing to ask.
    result = await run(*args)
    assert result.exit_code == 1 and "no ingredient left" in result.output

    lines = [{"raw_text": "JAM", "line_total": "3.00"}]
    await make_receipt_purchase(admin.id, shop["id"], lines)
    await owner_conn.execute("UPDATE purchase_line SET product_id = $1", uuid.UUID(product["id"]))
    await owner_conn.execute("UPDATE purchase SET status = 'committed'")
    result = await run(*args)
    assert result.exit_code == 0, result.output
    assert "Wrote 1 ingredient(s)" in result.output and "1 from a store with no" in result.output
    assert "_ plum jam" in (next(tmp_path.glob("main-*/round-1-sheet.txt"))).read_text()


async def test_several_kitchens_need_a_name(admin_client, owner_conn):
    await make_location(admin_client, "Harbor Grocer", "Harbor Grocer")

    async def find(name: str | None = None) -> uuid.UUID:
        async with get_sessionmaker()() as db:
            return (await trial.find_kitchen(db, name)).id

    with pytest.raises(trial.SheetError, match="No kitchen is set up"):
        await find()
    main = await kitchen(owner_conn, "Main")
    assert await find() == main
    await kitchen(owner_conn, "Cabin")
    with pytest.raises(trial.SheetError, match="--kitchen"):
        await find()
    assert await find("main") == main
    with pytest.raises(trial.SheetError, match="No such kitchen"):
        await find("Loft")


# --- the sheet and its score --------------------------------------------------------


def many(**counts: int) -> dict[str, Guess]:
    return {f"{s} {n}": Guess(s, "why") for s, count in counts.items() for n in range(count)}


def states(guesses: dict[str, Guess], names: list[str]) -> dict[str, int]:
    return {s: sum(guesses[n].state == s for n in names) for s in STATES}


def test_a_sheet_spreads_over_the_states_and_fills_up_from_the_others():
    rng = seeded(1)
    plenty = many(probably=30, maybe=30, unlikely=30, unknown=30)
    assert states(plenty, trial.pick(plenty, rng)) == trial.SHARES
    few = many(probably=30, maybe=3, unlikely=0, unknown=10)
    # 16 + 3 + 0 + 8 leaves 13 places, and there are 14 more of probably.
    assert states(few, trial.pick(few, rng)) == {
        "probably": 29,
        "maybe": 3,
        "unlikely": 0,
        "unknown": 8,
    }
    assert len(trial.pick(many(maybe=5), rng)) == 5


def mark(sheet: Path, answer) -> None:
    lines = []
    for line in sheet.read_text().splitlines():
        name = line.removeprefix("_ ")
        lines.append(line if line.startswith("#") else f"{answer(name)} {name}")
    sheet.write_text("\n".join(lines) + "\n")


def test_each_kitchen_has_its_own_rounds(tmp_path: Path):
    guesses = many(probably=5)
    for name in ("Main", "The Cabin"):
        mine = trial.kitchen_folder(tmp_path, HomeBase(id=uuid.uuid4(), name=name))
        sheet, count = trial.write_round(mine, name, guesses, TODAY, seeded(1))
        assert (sheet.name, count) == ("round-1-sheet.txt", 5)
    args = ["at-home", "score", "--folder", str(tmp_path)]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 1 and "--kitchen" in result.output
    assert "Round 1:" in CliRunner().invoke(cli, [*args, "--kitchen", "The Cabin"]).output
    assert CliRunner().invoke(cli, [*args, "--kitchen", "Loft"]).exit_code == 1


def test_a_round_from_sheet_to_score(tmp_path: Path):
    guesses = many(probably=40, maybe=10, unlikely=10, unknown=10)
    folder = tmp_path / "main"
    sheet, count = trial.write_round(folder, "Main", guesses, TODAY, seeded(2))
    assert count == 40
    # Nothing on the sheet gives the guess away.
    assert "why" not in sheet.read_text()
    runner = CliRunner()
    args = ["at-home", "score", "--folder", str(tmp_path)]
    assert "Too few to judge" in runner.invoke(cli, args).output

    missing = sorted(n for n in trial._guesses(folder, 1) if n.startswith("probably"))[:4]
    mark(sheet, lambda name: "n" if name in missing or name.startswith("unlikely") else "y")
    out = runner.invoke(cli, args).output
    assert "Probably: 12 of 16 were there" in out  # 75%
    assert "Unlikely: 8 of 8 were not there" in out and "Failed. Adjust" in out
    assert missing[0] not in out
    assert missing[0] in runner.invoke(cli, [*args, "--missed"]).output

    # A fresh sheet asks about nothing twice, and passes with 13 of 16.
    second, _ = trial.write_round(folder, "Main", guesses, TODAY, seeded(3))
    names = trial._guesses(folder, 2)
    assert not names.keys() & trial._guesses(folder, 1).keys()
    missing = sorted(n for n in names if n.startswith("probably"))
    mark(second, lambda name: "n" if name in missing[: len(missing) // 5] else "y")
    assert "Passed" in runner.invoke(cli, args).output


@pytest.mark.parametrize(("right", "passed"), [(8, True), (7, False)])
def test_eight_in_ten_passes(right: int, passed: bool):
    score = trial.Score()
    score.answered["probably"], score.right["probably"] = 10, right
    assert score.passed is passed
    score.answered["probably"] = 9
    assert score.passed is None


@pytest.mark.parametrize("line", ["maybe plum jam", "y something else", "y plum jam\ny plum jam"])
def test_a_sheet_that_cannot_be_read_says_which_line(tmp_path: Path, line: str):
    sheet, _ = trial.write_round(
        tmp_path, "Main", {"plum jam": Guess("maybe", "why")}, TODAY, seeded(1)
    )
    sheet.write_text(line)
    with pytest.raises(trial.SheetError, match=r"Line \d of the sheet"):
        trial.score_round(tmp_path, 1)


def test_scoring_with_no_sheet_says_what_to_do(tmp_path: Path):
    result = CliRunner().invoke(cli, ["at-home", "score", "--folder", str(tmp_path)])
    assert result.exit_code == 1 and "kerp at-home sheet" in result.output


def test_kitchens_whose_names_read_alike_keep_their_own_rounds(tmp_path):
    jam = {"plum jam": Guess("maybe", "why")}
    folders = []
    for name in ("Main kitchen", "Main-kitchen", "台所"):
        kitchen = HomeBase(id=uuid.uuid4(), name=name)
        mine = trial.kitchen_folder(tmp_path, kitchen)
        trial.write_round(mine, name, jam, TODAY, seeded(1))
        assert trial.only_folder(tmp_path, name.upper()) == mine
        kitchen.name = "Renamed"
        assert trial.kitchen_folder(tmp_path, kitchen) == mine
        folders.append(mine)
    assert len(set(folders)) == 3


def test_a_name_with_a_line_break_takes_one_line(tmp_path):
    jam = {"plum\n  jam\u2028(tart)": Guess("maybe", "why")}
    sheet, _ = trial.write_round(tmp_path, "Main", jam, TODAY, seeded(1))
    marked = sheet.read_text(encoding="utf-8").replace("_ plum jam (tart)", "y plum jam (tart)")
    sheet.write_text(marked, encoding="utf-8")
    assert trial.score_round(tmp_path, 1).right["maybe"] == 1
