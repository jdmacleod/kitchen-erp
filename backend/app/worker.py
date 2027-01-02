"""Ingest worker: claim one job at a time and run its current stage.

Claiming uses ``SELECT ... FOR UPDATE SKIP LOCKED`` on ``ingest_job`` so several
workers never collide and no broker is needed. A job is claimable when it is
``pending`` with no ``next_attempt_at`` or one in the past, or when it has been
``running`` longer than ``INGEST_LOCK_TIMEOUT_SECONDS`` (an abandoned lock).
The stage itself runs in :func:`app.ingest.stages.run_stage`.
"""

from __future__ import annotations

import asyncio
import os
import signal
import socket
import traceback
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.idempotency import sweep_expired
from app.core.logging import get_logger
from app.ingest.stages import RUNNABLE_STAGES, run_stage
from app.models import IngestJob
from app.schemas.recipes import ScanOut
from app.services import (
    catalog_cleanup,
    cpi,
    flyer_offers,
    flyers,
    lookups,
    naming,
    product_jobs,
    recipes,
    reread,
    resolution,
    row_boxes,
    store_decisions,
    store_filling,
    waiting_lines,
)

log = get_logger(__name__)

# How often an idle worker checks for listings due a refresh (the interval itself
# is LISTING_REFRESH_DAYS).
LISTING_REFRESH_CHECK_SECONDS = 3600
# How often answers kept for retries are swept, busy or idle (#635).
SWEEP_SECONDS = 3600
# How often an idle worker looks through the catalog as Tidy the catalog does, so
# the page's USDA guesses are kept before anyone opens it (issue 372).
CLEANUP_GUESS_SECONDS = 900


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


async def claim_job(db: AsyncSession, locked_by: str) -> IngestJob | None:
    """Lock and mark one claimable job as running; None when the queue is empty."""
    now = datetime.now(UTC)
    stale = now - timedelta(seconds=get_settings().ingest_lock_timeout_seconds)
    stmt = (
        select(IngestJob)
        .where(
            IngestJob.stage.in_(RUNNABLE_STAGES),
            or_(
                (IngestJob.status == "pending")
                & or_(IngestJob.next_attempt_at.is_(None), IngestJob.next_attempt_at <= now),
                (IngestJob.status == "running") & (IngestJob.locked_at < stale),
            ),
        )
        # A receipt already part-read is finished before a new one is started:
        # oldest-first alone left a read whose slow stages were done waiting
        # behind every older upload for a stage that takes milliseconds.
        .order_by(
            (IngestJob.stage == "captured").asc(),
            IngestJob.next_attempt_at.nulls_first(),
            IngestJob.created_at,
        )
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = (await db.execute(stmt)).scalar_one_or_none()
    if job is None:
        await db.rollback()
        return None
    job.status = "running"
    job.locked_at = now
    job.locked_by = locked_by
    await db.commit()
    return job


async def run_once(db: AsyncSession, *, locked_by: str | None = None, **kwargs: Any) -> bool:
    """Claim and run one stage of one job. Returns False when nothing was claimable."""
    job = await claim_job(db, locked_by or worker_id())
    if job is None:
        return False
    await run_stage(db, job, **kwargs)
    return True


# How many of a failure's innermost frames the log names.
ERROR_FRAMES = 4


def scan_log_fields(result: ScanOut) -> dict[str, Any]:
    """A recipe scan's counts for the log, under one key: ``created`` and others
    are LogRecord attributes, which ``extra`` may not overwrite."""
    return {"recipes": result.model_dump(mode="json")}


def loop_error_fields(exc: BaseException) -> dict[str, str]:
    """What to log when a loop iteration fails, with a next step when one is known.

    Compose starts the worker alongside the API, so on a fresh install it polls
    before anyone has run `kerp migrate` and every poll fails on a missing table.
    A bare "ProgrammingError" every five seconds reads like a broken install.

    ``where`` names the innermost frames as file, line and function, so an error
    can be traced. The message and locals stay out: they can carry recipe or
    receipt text (#477).
    """
    fields = {"exc_type": type(exc).__name__}
    frames = traceback.extract_tb(exc.__traceback__)[-ERROR_FRAMES:]
    if frames:
        fields["where"] = " < ".join(
            f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(frames)
        )
    seen: BaseException | None = exc
    while seen is not None:
        for candidate in (seen, getattr(seen, "orig", None)):
            if getattr(candidate, "sqlstate", None) == "42P01":  # undefined_table
                fields["hint"] = "the database has no schema yet; run `kerp migrate`"
                return fields
        seen = seen.__cause__
    return fields


def prepare() -> bool:
    """What the worker sets up before its loop. Receipts are resolved here, not in
    the api, so the model ranker is installed here too; True when it was."""
    return resolution.install_default_ranker()


async def _queue_listing_refreshes(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    try:
        async with sessionmaker() as db:
            queued = await lookups.queue_listing_refreshes(db)
        if queued:
            log.info("listing refreshes queued", extra={"count": queued})
    except Exception as exc:
        log.error("listing refresh error", extra=loop_error_fields(exc))


async def _queue_flyer_runs(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    try:
        async with sessionmaker() as db:
            queued = await flyers.queue_flyer_runs(db)
        if queued:
            log.info("flyer reads queued", extra={"count": queued})
    except Exception as exc:
        log.error("flyer queue error", extra=loop_error_fields(exc))


async def _match_learned_wording(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Resolve waiting lines whose wording is already learned: after a migration re-keys
    wording, and any other way one is missed (#589)."""
    try:
        async with sessionmaker() as db:
            matched = await waiting_lines.match_wording(db)
        if matched:
            log.info("waiting lines matched", extra={"count": matched})
    except Exception as exc:
        log.error("waiting lines error", extra=loop_error_fields(exc))


async def _fetch_cpi(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """The monthly CPI figures, asked for at most once a day while one is missing (20, 2Y-2)."""
    try:
        async with sessionmaker() as db:
            stored = await cpi.fetch_if_due(db)
        if stored is not None:
            log.info("cpi fetched", extra={"count": stored})
    except cpi.CpiError as exc:
        log.warning("cpi not fetched", extra={"reason": str(exc)})
    except Exception as exc:
        log.error("cpi error", extra=loop_error_fields(exc))


async def _fill_store_proposal(sessionmaker: async_sessionmaker[AsyncSession]) -> bool:
    """One proposal at most. In a session of its own, so that one which can't be
    filled never holds up the work after it."""
    try:
        async with sessionmaker() as db:
            return await store_decisions.settle_once(db) or await store_filling.fill_once(db)
    except Exception as exc:
        log.error("store proposal error", extra=loop_error_fields(exc))
        return False


async def _sweep_answers(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Delete answers kept for retries once past IDEMPOTENCY_TTL_HOURS (#635)."""
    try:
        async with sessionmaker() as db:
            swept = await sweep_expired(db)
        if swept:
            log.info("kept answers swept", extra={"count": swept})
    except Exception as exc:
        log.error("kept answers sweep error", extra=loop_error_fields(exc))


async def _hourly(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    await _queue_listing_refreshes(sessionmaker)
    # ...and each enabled source's weekly circular, once no receipt is being read (18, 2U).
    await _queue_flyer_runs(sessionmaker)
    await _match_learned_wording(sessionmaker)
    await _fetch_cpi(sessionmaker)


async def _keep_cleanup_guesses(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Look through the catalog as the page would, which keeps any guess not yet kept."""
    try:
        async with sessionmaker() as db:
            await catalog_cleanup.suggestions(db)
    except Exception as exc:
        log.error("cleanup guess error", extra=loop_error_fields(exc))


async def _scan_recipes(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    try:
        async with sessionmaker() as db:
            result = await recipes.scan(db)
        if result.mounted and result.changed:
            log.info("recipes scanned", extra=scan_log_fields(result))
    except Exception as exc:
        log.error("recipe scan error", extra=loop_error_fields(exc))


async def run(poll_seconds: float = 5.0) -> None:  # noqa: C901
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    me = worker_id()
    ranker = prepare()
    log.info("worker started", extra={"poll_seconds": poll_seconds, "worker": me, "ranker": ranker})
    sessionmaker = get_sessionmaker()
    last_sweep = float("-inf")
    last_refresh = float("-inf")
    last_scan = float("-inf")
    last_guess = float("-inf")
    unreadable_boxes: set[uuid.UUID] = set()
    while not stop.is_set():
        # Before any job, so that a long backlog can't put it off.
        if loop.time() - last_sweep >= SWEEP_SECONDS:
            last_sweep = loop.time()
            await _sweep_answers(sessionmaker)
        try:
            async with sessionmaker() as db:
                ran = await run_once(db, locked_by=me)
                # Receipts first, then a receipt read again (2S), then the row
                # boxes of one read receipt (issue 380), then product work (1I),
                # then one line for the naming pass (#88).
                if not ran:
                    ran = await reread.run_read_once(db, locked_by=me)
                # ...then what a new store's receipts say about it (19, 6D).
                if not ran:
                    ran = await _fill_store_proposal(sessionmaker)
                if not ran:
                    ran = await row_boxes.run_once(db, unreadable_boxes)
                if not ran:
                    ran = await product_jobs.run_once(db, locked_by=me)
                if not ran:
                    # Then one naming line, else links for offers kept before 2U-3, else the
                    # model's pick for a watched flyer offer.
                    ran = (
                        await naming.run_suggestion_once(db)
                        or await flyer_offers.link_unlinked_once(db, flyers.today())
                        or await flyer_offers.rank_once(db, flyers.today())
                    )
        except Exception as exc:  # the database itself is unreachable, most likely
            log.error("worker loop error", extra=loop_error_fields(exc))
            ran = False
        if ran:
            continue
        # Idle: at most hourly, queue listings due a refresh for the products helper.
        if loop.time() - last_refresh >= LISTING_REFRESH_CHECK_SECONDS:
            last_refresh = loop.time()
            await _hourly(sessionmaker)
        # Idle: every RECIPES_SCAN_SECONDS, bring the recipe index up to date with
        # the mount (07, 3A). A missing mount makes the scan a no-op.
        scan_seconds = get_settings().recipes_scan_seconds
        if scan_seconds > 0 and loop.time() - last_scan >= scan_seconds:
            last_scan = loop.time()
            await _scan_recipes(sessionmaker)
        # Idle: keep Tidy the catalog's USDA guesses for the names that need them.
        if loop.time() - last_guess >= CLEANUP_GUESS_SECONDS:
            last_guess = loop.time()
            await _keep_cleanup_guesses(sessionmaker)
        try:
            await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
        except TimeoutError:
            continue
    log.info("worker stopped")
