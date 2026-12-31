"""`kerp recipes cost-report`: how many recipe lines have a price, by group (07, 3D; issue 610).

Read-only, over the snapshots the recipes list shows: the ``latest`` basis with
no window or quality floor, for each recipe's current content. The text is
stable, so runs before and after a costing change compare with ``diff``: counts
come first in fixed columns, names last, and nothing in it is a time.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Recipe, RecipeCostSnapshot
from app.schemas.recipe_facets import GroupBy
from app.services.recipe_costing import COSTING_VERSION
from app.services.recipe_facets import folders_of, tags_of

# How the row of recipes in no folder, or with no tag, prints. Its key is None and
# names print quoted, so a tag called "(no tag)" is another row.
UNGROUPED = {GroupBy.folder: "(no folder)", GroupBy.tag: "(no tag)"}


@dataclass
class Counts:
    """One row. ``lines`` is the sum of the six statuses after it."""

    recipes: int = 0
    uncosted: int = 0  # recipes with no cost for their current content
    lines: int = 0
    priced: int = 0
    posted: int = 0
    unpriced: int = 0
    unconvertible: int = 0
    unmapped: int = 0
    negligible: int = 0

    def add(self, other: Counts) -> None:
        for f in fields(self):
            setattr(self, f.name, getattr(self, f.name) + getattr(other, f.name))


@dataclass
class RecipeRow:
    path: str
    tags: object  # the front matter value, whatever the file says
    counts: Counts
    outdated: bool = False  # costed by an earlier version of the costing rules


@dataclass
class CostReport:
    by: GroupBy
    groups: dict[str | None, Counts]
    total: Counts  # each recipe once, however many groups it is in
    outdated: int = 0
    missing: int = 0  # recipes whose file is gone, left out of every count


def _groups_of(row: RecipeRow, by: GroupBy) -> list[str | None]:
    if by is GroupBy.recipe:
        return [row.path]
    found = folders_of(row.path) if by is GroupBy.folder else tags_of(row.tags)
    return [*found] or [None]


def build(rows: Iterable[RecipeRow], by: GroupBy, missing: int = 0) -> CostReport:
    """Group the rows. A recipe counts in every folder above it, or in each of its tags."""
    groups: dict[str | None, Counts] = {}
    report = CostReport(by, groups, Counts(), missing=missing)
    for row in rows:
        report.total.add(row.counts)
        report.outdated += row.outdated
        for name in _groups_of(row, by):
            groups.setdefault(name, Counts()).add(row.counts)
    return report


def text(report: CostReport) -> str:
    """The report as fixed-width text, named groups in order and the total last."""
    names = [f.name for f in fields(Counts)]

    def line(cells: Iterable[object], name: str) -> str:
        return " ".join(f"{c!s:>{len(n)}}" for c, n in zip(cells, names, strict=True)) + f"  {name}"

    out = [line(names, report.by)]
    if None in report.groups:
        out.append(line(astuple(report.groups[None]), UNGROUPED[report.by]))
    # ``repr`` keeps a name on one line, whatever it holds, and no two names alike.
    named = sorted(name for name in report.groups if name is not None)
    out += [line(astuple(report.groups[name]), repr(name)) for name in named]
    out.append(line(astuple(report.total), "TOTAL (each recipe once)"))
    if report.missing:
        out.append(f"Left out, file missing: {report.missing}")
    if report.outdated:
        out.append(f"Counted above, but costed by an earlier version: {report.outdated}")
    return "\n".join(out)


async def cost_report(db: AsyncSession, by: GroupBy) -> CostReport:
    snap = RecipeCostSnapshot
    found = await db.execute(
        select(
            Recipe.path,
            Recipe.status,
            Recipe.front_matter["tags"],
            snap.costing_version,
            snap.lines_total,
            snap.lines_priced,
            snap.lines_posted,
            snap.lines_unpriced,
            snap.lines_unconvertible,
            snap.lines_unmapped,
            snap.lines_negligible,
        ).outerjoin(
            snap,
            and_(
                snap.recipe_id == Recipe.id,
                snap.content_hash == Recipe.content_hash,
                snap.basis == "latest",
                snap.window_days.is_(None),
                snap.min_quality.is_(None),
            ),
        )
    )
    rows: list[RecipeRow] = []
    missing = 0
    for path, status, tags, version, *lines in found:
        if status == "missing":
            missing += 1
        elif version is None:
            rows.append(RecipeRow(path, tags, Counts(recipes=1, uncosted=1)))
        else:
            rows.append(RecipeRow(path, tags, Counts(1, 0, *lines), version != COSTING_VERSION))
    return build(rows, by, missing)
