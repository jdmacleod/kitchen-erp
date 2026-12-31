"""`kerp recipes cost-report` (issue 610). Recipes, tags and prices are invented."""

from __future__ import annotations

import os
import subprocess
import sys

import httpx
from sqlalchemy import text as sql

from app.core.db import get_sessionmaker
from app.schemas.recipe_facets import GroupBy
from app.services import recipe_cost_report
from app.services.recipe_cost_report import Counts, RecipeRow, build, text
from tests.conftest import BACKEND_ROOT
from tests.pricebook_helpers import make_location, make_product, shelf
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401
from tests.test_posted_prices import post_listing_price

ROWS = [
    RecipeRow("mains/pasta/shells.cook", ["quick", "cheap"], Counts(1, 0, 5, 3, 1, 1)),
    RecipeRow("mains/stew.cook", ["quick"], Counts(1, 0, 4, 2, 0, 0, 1, 1), outdated=True),
    RecipeRow("broth.cook", "quick, cheap", Counts(1, 1)),
]


def test_a_recipe_counts_in_every_folder_above_it_and_once_in_the_total():
    report = build(ROWS, GroupBy.folder)
    assert report.groups == {
        "mains": Counts(2, 0, 9, 5, 1, 1, 1, 1),
        "mains/pasta": Counts(1, 0, 5, 3, 1, 1),
        None: Counts(1, 1),
    }
    assert report.total == Counts(3, 1, 9, 5, 1, 1, 1, 1)
    assert report.outdated == 1


def test_a_recipe_counts_in_each_of_its_tags_and_a_string_is_no_tag():
    report = build(ROWS, GroupBy.tag)
    assert {name: c.recipes for name, c in report.groups.items()} == {
        "quick": 2,
        "cheap": 1,
        None: 1,
    }
    assert report.total == build(ROWS, GroupBy.recipe).total


def test_the_text_is_the_same_whatever_order_the_rows_came_in():
    report = build(ROWS, GroupBy.recipe, missing=2)
    assert text(report) == text(build(reversed(ROWS), GroupBy.recipe, missing=2))
    head, *rows, missing, outdated = text(report).splitlines()
    assert head == (
        "recipes uncosted lines priced posted unpriced unconvertible unmapped negligible  recipe"
    )
    assert [(" ".join(row.split()[:9]), row.split(maxsplit=9)[-1]) for row in rows] == [
        ("1 1 0 0 0 0 0 0 0", "'broth.cook'"),
        ("1 0 5 3 1 1 0 0 0", "'mains/pasta/shells.cook'"),
        ("1 0 4 2 0 0 1 1 0", "'mains/stew.cook'"),
        ("3 1 9 5 1 1 1 1 0", "TOTAL (each recipe once)"),
    ]
    # The counts sit under their headings and end where the names begin.
    assert {row[: len(head) - len("  recipe")][-1] for row in rows} == {"0"}
    assert missing == "Left out, file missing: 2"
    assert outdated == "Counted above, but costed by an earlier version: 1"


def test_no_two_names_print_alike_and_each_stays_on_one_line():
    tags = ["two\nlines", "two\\nlines", "(no tag)", "\x1b[2J"]
    rows = [RecipeRow("a.cook", tags, Counts(1)), RecipeRow("b.cook", None, Counts(1))]
    out = text(build(rows, GroupBy.tag)).splitlines()
    names = [row.split(maxsplit=9)[-1] for row in out[1:-1]]
    assert names == ["(no tag)", "'\\x1b[2J'", "'(no tag)'", "'two\\nlines'", "'two\\\\nlines'"]


def test_no_recipes_is_a_zero_total():
    assert len(text(build([], GroupBy.folder)).splitlines()) == 2


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - our own command, with the test's own arguments
        [sys.executable, "-m", "app.cli", "recipes", "cost-report", *args],
        cwd=BACKEND_ROOT,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
    )


async def test_it_reads_the_cost_of_the_current_content_only(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    loc = await make_location(admin_client, "Harbor Market", "Harbor Market")
    barley = await make_product(admin_client, "Barley", "Barley bag", pack_qty="1", pack_unit="kg")
    await shelf(admin_client, barley["id"], loc["id"], "4.00")
    leek = await make_product(admin_client, "Leek", "Leek bag", pack_qty="1", pack_unit="kg")
    await post_listing_price(loc, leek, "3.00")

    recipes_repo.write("soups/bowl.cook", "Serve @barley{200%g}, @leek{100%g} and @moon root{2}.\n")
    recipes_repo.write("soups/gone.cook", "Serve @barley{200%g}.\n")
    assert (await admin_client.post("/api/v1/recipes/rescan")).status_code == 200
    recipes_repo.remove("soups/gone.cook")
    assert (await admin_client.post("/api/v1/recipes/rescan")).status_code == 200
    # Another basis has a snapshot of its own, which must not count twice.
    rows = (await admin_client.get("/api/v1/recipes")).json()["items"]
    bowl = next(r for r in rows if r["path"] == "soups/bowl.cook")
    for basis in ("latest", "cheapest"):
        r = await admin_client.get(f"/api/v1/recipes/{bowl['id']}/cost", params={"basis": basis})
        assert r.status_code == 200, r.text

    async with get_sessionmaker()() as db:
        report = await recipe_cost_report.cost_report(db, GroupBy.folder)
        expected = Counts(recipes=1, lines=3, priced=1, posted=1, unmapped=1)
        assert report.groups == {"soups": expected}
        assert (report.total, report.missing, report.outdated) == (expected, 1, 0)

        await db.execute(sql("UPDATE recipe_cost_snapshot SET costing_version = 0"))
        assert (await recipe_cost_report.cost_report(db, GroupBy.tag)).outdated == 1
        # Content that has changed since has no cost yet, rather than the old one.
        await db.execute(sql("UPDATE recipe_cost_snapshot SET content_hash = 'older'"))
        report = await recipe_cost_report.cost_report(db, GroupBy.folder)
        assert report.total == Counts(recipes=1, uncosted=1)
        await db.rollback()


def test_the_command_prints_the_report_and_refuses_another_grouping():
    out = _run("--by", "tag")
    assert out.returncode == 0, out.stderr
    assert out.stdout.splitlines()[-1].endswith("  TOTAL (each recipe once)")
    assert _run("--by", "colour").returncode == 2
