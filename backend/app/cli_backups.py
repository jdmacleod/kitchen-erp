"""`kerp backup`, `kerp restore`, `kerp backup-nightly` and `kerp backup-drill`.

Their own module because `app/cli.py` is at its size baseline and may only
shrink, and because backups are one responsibility: writing one, restoring one,
scheduling them, and proving a restore works.

These are root commands, not a `kerp backups …` group: `make up`,
`docs/operations.md` and the household's own habits name them as they are.
`register(cli)` attaches them to the root application.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from app.core.config import get_settings
from app.core.logging import configure_logging

# Commands are declared against a private application and copied onto the root
# one by `register`, so this module needs no import of `app.cli` (which imports
# this one).
_register = typer.Typer()

OUT_OPTION = typer.Option(..., "--out", file_okay=False, resolve_path=True)
FROM_OPTION = typer.Option(..., "--from", exists=True, file_okay=False, resolve_path=True)
FORCE_OPTION = typer.Option(False, "--force", help="overwrite a non-empty database")


BACKUP_FORCE = typer.Option(False, "--force", help="replace a backup already in the directory")


@_register.command("backup")
def backup(out: Path = OUT_OPTION, force: bool = BACKUP_FORCE) -> None:
    """Write a database dump, the receipt images, and a manifest to a directory."""
    from app.core.db import dispose_engine, get_sessionmaker
    from app.core.errors import ApiError
    from app.services.backup import VerifyFailed
    from app.services.backup import backup as _backup

    async def _run() -> None:
        async with get_sessionmaker()() as db:
            try:
                manifest = await _backup(db, out, force=force)
            except (ApiError, VerifyFailed) as exc:
                typer.echo(f"error: {exc}", err=True)
                raise typer.Exit(code=1) from exc
        await dispose_engine()
        typer.echo(
            f"backup written to {out}: {manifest['counts']}, "
            f"{len(manifest['receipts'])} receipt image(s) and "
            f"{len(manifest['media'])} photo file(s)"
        )

    asyncio.run(_run())


@_register.command("restore")
def restore(src: Path = FROM_OPTION, force: bool = FORCE_OPTION) -> None:
    """Restore a backup directory into this deployment."""
    from app.core.db import dispose_engine, get_sessionmaker
    from app.core.errors import ApiError
    from app.services.backup import restore as _restore

    async def _run() -> None:
        async with get_sessionmaker()() as db:
            try:
                result = await _restore(db, src, force=force)
            except ApiError as exc:
                typer.echo(f"error: {exc.message}", err=True)
                raise typer.Exit(code=1) from exc
        await dispose_engine()
        typer.echo(
            f"restored {result['counts']}, {result['restored_receipts']} receipt image(s) "
            f"and {result['restored_media']} photo file(s)"
        )
        for path in result["media_mismatches"]:
            typer.echo(f"hash mismatch: media/{path}", err=True)
        if result["media_mismatches"]:
            raise typer.Exit(code=1)

    asyncio.run(_run())


BACKUP_ONCE = typer.Option(False, "--once", help="run one pass now and exit, instead of scheduling")


@_register.command("backup-nightly")
def backup_nightly(once: bool = BACKUP_ONCE) -> None:
    """Back up every night at BACKUP_AT, or once now with --once.

    Writes a `backup_run` row for each pass and exits non-zero when a `--once`
    pass failed, so `make backup-now` fails loudly. A night already backed up is
    not a failure: it says so, writes no row, and exits 0. The scheduled form runs
    until stopped; with BACKUP_ENABLED=false it idles.
    """
    from app.core.config import get_settings
    from app.services.backup_nightly import AlreadyRunning, loop, run_pass

    configure_logging(get_settings().log_level)

    async def _run() -> None:
        if not once:
            await loop()
            return
        try:
            result = await run_pass()
        except AlreadyRunning as exc:
            typer.echo("a backup is already running", err=True)
            raise typer.Exit(code=1) from exc
        if result.code == "skipped":
            typer.echo(f"{result.slot} is already backed up; nothing to do")
            return
        if result.code != "ok":
            typer.echo(f"backup failed ({result.code}): {result.error}", err=True)
            typer.echo(f"see docs/operations.md#{result.code}", err=True)
            raise typer.Exit(code=1)
        typer.echo(f"backup written: {result.slot}, {(result.size or 0) / 1_000_000:.0f} MB")

    asyncio.run(_run())


DRILL_FROM = typer.Option(
    None,
    "--from",
    exists=True,
    file_okay=False,
    resolve_path=True,
    help="a backup directory to drill; the newest one by default",
)


@_register.command("backup-drill")
def backup_drill(src: Path | None = DRILL_FROM) -> None:
    """Restore a backup into a throwaway database and check it end to end.

    Exits non-zero when anything differs: a table count, a file hash, the
    migration revision, or the runtime role's ability to read the result. Writes
    one `backup_run` row of kind `drill` either way.
    """
    from app.services.backup_drill import run_drill
    from app.services.backup_nightly import AlreadyRunning

    configure_logging(get_settings().log_level)

    async def _run() -> None:
        try:
            result = await run_drill(src)
        except AlreadyRunning as exc:
            typer.echo("a backup or drill is already running", err=True)
            raise typer.Exit(code=1) from exc
        for line in result.lines():
            typer.echo(line, err=not result.ok)
        if not result.ok:
            raise typer.Exit(code=1)

    asyncio.run(_run())


def register(cli: typer.Typer) -> None:
    """Attach these commands to the root `kerp` application."""
    cli.registered_commands.extend(_register.registered_commands)
