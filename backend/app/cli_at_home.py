"""`kerp at-home`: test the "probably at home" guess against a real kitchen (21, 5A)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import typer

at_home_cli = typer.Typer(
    help='Test the "probably at home" guess before anything is built on it (21, 5A).',
    no_args_is_help=True,
)

FOLDER = typer.Option(
    Path("/data/at-home"), "--folder", help="Where the sheets are kept. Never commit it."
)


@at_home_cli.command("sheet")
def sheet(
    kitchen: str | None = typer.Option(None, "--kitchen", help="Needed with several kitchens."),
    folder: Path = FOLDER,
) -> None:
    """Write a sheet of about 40 ingredients to check against the kitchen.

    The guesses are kept in a file beside it: don't open that one before you have
    answered. Changes nothing in the database.
    """
    import random

    from app.core.db import dispose_engine, get_sessionmaker
    from app.services import at_home_trial as service
    from app.services.best_by import local_date

    today = local_date(datetime.now(UTC))

    async def _run() -> tuple[Path, str, service.Kitchen]:
        try:
            async with get_sessionmaker()() as db:
                found = await service.find_kitchen(db, kitchen)
                kitchen_id, name = found.id, found.name
                mine = service.kitchen_folder(folder, found)
                await db.rollback()  # the guesses are read in a read-only transaction
                return mine, name, await service.guess_all(db, kitchen_id, today)
        finally:
            await dispose_engine()

    try:
        mine, name, seen = asyncio.run(_run())
        path, count = service.write_round(mine, name, seen.guesses, today, random.SystemRandom())
    except service.SheetError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Wrote {count} ingredient(s) to {path}.")
    typer.echo("Mark each y or n today, before you shop or cook, then run: kerp at-home score")
    typer.echo(
        f"Not counted: {seen.in_review} purchase(s) still in review, "
        f"{seen.no_kitchen} from a store with no kitchen."
    )


@at_home_cli.command("score")
def score(
    kitchen: str | None = typer.Option(None, "--kitchen", help="Needed with several kitchens."),
    number: int | None = typer.Option(None, "--round", help="The latest unless given."),
    missed: bool = typer.Option(
        False, "--missed", help="Also name what was guessed wrong. Don't share that part."
    ),
    folder: Path = FOLDER,
) -> None:
    """Score a marked sheet. Prints counts only, unless asked what was missed."""
    from app.services import at_home_trial as service

    try:
        mine = service.only_folder(folder, kitchen)
        number = service.rounds(mine) if number is None else number
        found = service.score_round(mine, number)
    except service.SheetError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None
    right, asked = found.right, found.answered
    typer.echo(f"Round {number}: {sum(asked.values())} answered, {found.skipped} skipped.")
    typer.echo(f"  Probably: {right['probably']} of {asked['probably']} were there")
    typer.echo(f"  Maybe: {right['maybe']} of {asked['maybe']} were there")
    typer.echo(f"  Unlikely: {right['unlikely']} of {asked['unlikely']} were not there")
    typer.echo(f"  Unknown: {right['unknown']} of {asked['unknown']} were there")
    if found.passed is None:
        typer.echo(f"Too few to judge: it takes {service.ENOUGH} answers to probably.")
    elif found.passed:
        typer.echo("Passed: at least 8 in 10 of probably were there.")
    elif number == 1:
        typer.echo("Failed. Adjust the values once, then check a fresh sheet.")
    else:
        typer.echo("Failed again: 5A is dropped, and Cook starts from picked ingredients.")
    if missed:
        for line in found.missed:
            typer.echo(f"  {line}")
