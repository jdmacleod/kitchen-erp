"""`kerp product-updates`: the queue of Product updates lookups open (04, 2N; #588)."""

from __future__ import annotations

import asyncio

import typer

updates_cli = typer.Typer(help="Product updates opened by lookups.", no_args_is_help=True)


@updates_cli.callback()
def _updates() -> None:
    """Keeps `close-repeats` a subcommand while it is the only one."""


@updates_cli.command("close-repeats")
def close_repeats(
    dry_run: bool = typer.Option(False, "--dry-run", help="count them and change nothing"),
) -> None:
    """Close waiting updates that say nothing new or repeat one already asked.

    Lookups no longer open these; run it once for the ones opened before that.
    """
    from app.core.db import dispose_engine, get_sessionmaker
    from app.services import product_updates

    async def _run() -> product_updates.Tidied:
        async with get_sessionmaker()() as db:
            done = await product_updates.close_repeats(db, dry_run=dry_run)
        await dispose_engine()
        return done

    done = asyncio.run(_run())
    verb = "would close" if dry_run else "closed"
    typer.echo(f"{verb} {done.closed} of {done.waiting} waiting product update(s)")
