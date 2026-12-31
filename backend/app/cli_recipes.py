"""`kerp recipes`: the recipe vocabulary on the host (07, 1G amendments; package 9).

Three commands over a directory of ``.cook`` files: ``vocabulary`` reports every
distinct ingredient name bucketed against the catalog, ``lint`` lists the names
that are neither a name nor a spelling (``--strict`` fails on them), and
``conform`` rewrites drift names to their target, in place, with every other
byte unchanged. The catalog's names and spellings come from the database; the
files are read from the path given, or, for the two read-only commands, from the
configured recipes mount. ``conform`` always needs an explicit ``--path`` and
never commits: the running application never writes to the mount, and `git`
is a person's job.

A fourth command, ``rescan``, runs one scan of the configured mount now, as
``POST /api/v1/recipes/rescan`` does, for the operator who has just run
``make seed-examples`` and does not want to wait for the worker (package 10).
A fifth, ``cost-report``, reads the stored costs and changes nothing (issue 610).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from app.schemas.recipe_facets import GroupBy

if TYPE_CHECKING:
    from app.services.recipe_vocabulary import CookFile

recipes_cli = typer.Typer(
    help="The recipe vocabulary: report, lint and conform .cook files on the host.",
    no_args_is_help=True,
)

PATH_OPTION = typer.Option(
    None,
    "--path",
    help="Directory of .cook files. Default: the configured recipes mount.",
    exists=True,
    file_okay=False,
    resolve_path=True,
)
REQUIRED_PATH_OPTION = typer.Option(
    ...,
    "--path",
    help="Directory of .cook files to rewrite. Required: conform never defaults to the mount.",
    exists=True,
    file_okay=False,
    resolve_path=True,
)
OUT_OPTION = typer.Option(
    None,
    "--out",
    help="Write the report here (.json, or .csv by suffix). Default: under data/vocabulary/.",
    dir_okay=False,
    resolve_path=True,
)
STRICT_OPTION = typer.Option(
    False,
    "--strict",
    help="Exit 1 when any name is drift or unknown, a file does not parse, or a recipe "
    "reference is missing, leaves the root, goes round, or meets a yield that doesn't parse.",
)
APPLY_OPTION = typer.Option(
    False, "--apply", help="Write the rewrites. Without it, print them as a unified diff."
)


def _context():
    """The catalog's names, spellings, negligible and ignored names, loaded once."""
    from app.core.db import dispose_engine, get_sessionmaker
    from app.services.recipe_resolution import load_context

    async def _run():
        async with get_sessionmaker()() as db:
            ctx = await load_context(db)
        await dispose_engine()
        return ctx

    return asyncio.run(_run())


def _root(path: Path | None) -> Path:
    if path is not None:
        return path
    from app.core.config import get_settings

    root = Path(get_settings().recipes_path)
    if not root.is_dir():
        typer.echo(f"error: no recipes directory at {root}; pass --path", err=True)
        raise typer.Exit(code=2)
    return root


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


@recipes_cli.command("vocabulary")
def vocabulary(path: Path | None = PATH_OPTION, out: Path | None = OUT_OPTION) -> None:
    """Report every distinct ingredient name bucketed against the catalog; write it to a file."""
    from app.services import recipe_vocabulary as vocab

    root = _root(path)
    ctx = _context()
    report = vocab.build_report(ctx, root, vocab.read_files(root))
    typer.echo(vocab.table(report))
    written = report.write(out or vocab.default_report_path())
    typer.echo(f"Report written to {written}")


@recipes_cli.command("lint")
def lint(path: Path | None = PATH_OPTION, strict: bool = STRICT_OPTION) -> None:
    """List names that are neither a name nor a spelling, with a suggestion where there is one."""
    from app.services import recipe_vocabulary as vocab

    root = _root(path)
    ctx = _context()
    files = vocab.read_files(root)
    report = vocab.build_report(ctx, root, files)
    for err in report.parse_errors:
        typer.echo(f"parse error  {err['path']}: {err['error']}", err=True)
    hints = _reference_hints(files) + _recipe_ref_issues(files)
    flagged = report.flagged()
    for n in flagged:
        typer.echo(
            f"{n.bucket:<8} {vocab.describe(n)}  "
            f"[{_plural(n.count, 'line')} in {_plural(len(n.files), 'file')}]"
        )
    drift = sum(1 for n in flagged if n.bucket == "drift")
    unknown = len(flagged) - drift
    if not flagged and not report.parse_errors and not hints:
        typer.echo(f"Every name in {_plural(report.files, 'file')} is a name or a spelling.")
        return
    typer.echo(
        f"{_plural(report.files, 'file')}: {drift} drift, {unknown} unknown, "
        f"{_plural(hints, 'reference')}, {_plural(len(report.parse_errors), 'parse error')}."
    )
    if strict:
        raise typer.Exit(code=1)


def _reference_hints(files: list[CookFile]) -> int:
    """Print each ingredient line that reads as an `@&` reference (issue 367), or
    that names no ingredient before a `|`. A bare repeat (issue 434) is printed as
    advice but not counted: it may be meant, so `--strict` never fails on it."""
    from app.recipes.cooklang import Recipe
    from app.recipes.cooklang.hints import alias_hints, reference_hints, repeat_hints
    from app.services.recipe_lookup import never_costed

    skip = never_costed()
    count = 0
    for f in files:
        if not isinstance(f.parsed, Recipe):
            continue
        for tag, found in (
            ("refer", reference_hints(f.parsed)),
            ("alias", alias_hints(f.parsed)),
            ("repeat", repeat_hints(f.parsed, skip)),
        ):
            for hint in found:
                count += tag != "repeat"
                typer.echo(
                    f"{tag:<8} {f.rel}:{hint.line}  @{hint.written} {hint.why}: "
                    f"write {hint.suggestion}"
                )
    return count


def _recipe_ref_issues(files: list[CookFile]) -> int:
    """Print each recipe reference that names no file, leaves the root, goes round
    in a cycle, or points at a recipe whose `yield:` doesn't parse (#526)."""
    from app.recipes.refs import lint_refs

    issues = lint_refs({f.rel: f.parsed for f in files})
    for issue in issues:
        where = f"{issue.path}:{issue.line}" if issue.line else issue.path
        typer.echo(f"{'recipe':<8} {where}  {issue.message}")
    return len(issues)


@recipes_cli.command("conform")
def conform(path: Path = REQUIRED_PATH_OPTION, apply: bool = APPLY_OPTION) -> None:
    """Rewrite drift names to their target in place. Prints a diff unless --apply; never commits."""
    from app.services import recipe_vocabulary as vocab

    ctx = _context()
    plan = vocab.plan_conform(ctx, path, vocab.read_files(path))
    for err in plan.parse_errors:
        typer.echo(f"parse error  {err['path']}: {err['error']}  (skipped)", err=True)
    for err in plan.unsafe:
        typer.echo(f"skipped  {err['path']}: {err['error']}", err=True)
    if not plan.changes:
        typer.echo("No drift: nothing to rewrite.")
        return
    tokens = plan.tokens
    if not apply:
        typer.echo(vocab.unified_diff(plan), nl=False)
        typer.echo(
            f"{_plural(tokens, 'rewrite')} in {_plural(len(plan.changes), 'file')} would be made. "
            "Run with --apply to write them."
        )
        return
    written = vocab.apply_plan(plan)
    typer.echo(f"Rewrote {_plural(tokens, 'token')} in {_plural(len(written), 'file')}:")
    for rel in written:
        typer.echo(f"  {rel}")
    typer.echo("Nothing was committed: read `git diff` in the repository and commit it yourself.")


REPARSE_OPTION = typer.Option(
    False,
    "--reparse",
    help="Re-read every file, changed or not: after an upgrade that reads recipes differently.",
)


@recipes_cli.command("rescan")
def rescan(reparse: bool = REPARSE_OPTION) -> None:
    """Scan the configured recipes mount now and say what changed (07, 3A)."""
    from app.core.db import dispose_engine, get_sessionmaker
    from app.services.recipes import scan

    async def _run():
        async with get_sessionmaker()() as db:
            out = await scan(db, reparse=reparse)
        await dispose_engine()
        return out

    out = asyncio.run(_run())
    if not out.mounted:
        typer.echo("No recipes directory is mounted: nothing to scan.")
        return
    typer.echo(
        f"Scanned {_plural(out.files, 'file')}: {out.created} new, {out.updated} changed, "
        f"{out.moved} moved, {out.missing} missing, "
        f"{_plural(out.parse_errors, 'parse error')}, {out.settling} still settling."
    )
    for ref in out.missing_refs:
        where = ref.target or "outside the recipes directory"
        typer.echo(f"no recipe  {ref.referrer_path}: @{ref.ref_path} names {where}")


BY_OPTION = typer.Option(
    GroupBy.folder,
    "--by",
    help="One row for each folder (sub-folders included), each tag, or each recipe.",
)


@recipes_cli.command("cost-report")
def cost_report_command(by: GroupBy = BY_OPTION) -> None:
    """Count the priced, posted and unpriced lines of the recipes. Reads only.

    The output is stable: save it before and after a change and compare with diff.
    """
    from app.core.db import dispose_engine, get_sessionmaker
    from app.services import recipe_cost_report

    async def _run():
        async with get_sessionmaker()() as db:
            report = await recipe_cost_report.cost_report(db, by)
        await dispose_engine()
        return report

    typer.echo(recipe_cost_report.text(asyncio.run(_run())))
