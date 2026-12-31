"""`kerp cpi`: the Consumer Price Index beside the price changes (20, 2Y-2)."""

from __future__ import annotations

import asyncio

import typer

cpi_cli = typer.Typer(help="Consumer Price Index figures (20, 2Y-2).", no_args_is_help=True)


@cpi_cli.command("fetch")
def cpi_fetch() -> None:
    """Ask the US Bureau of Labor Statistics now, instead of waiting for the worker.

    Sends the series codes for the US and for CPI_AREA, and nothing else. It counts
    towards the limit of one request a day, and is refused when that is used up.
    """
    from app.core.config import get_settings
    from app.core.db import dispose_engine, get_sessionmaker
    from app.services import cpi

    if not get_settings().enable_cpi:
        typer.echo("The CPI is off. Set ENABLE_CPI=true to use it.", err=True)
        raise typer.Exit(1)

    async def _run() -> int:
        try:
            async with get_sessionmaker()() as db:
                return await cpi.fetch(db)
        finally:
            await dispose_engine()

    try:
        count = asyncio.run(_run())
    except cpi.CpiError as exc:
        typer.echo(f"{exc} Nothing stored was changed.", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"stored {count} monthly values")
