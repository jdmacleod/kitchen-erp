"""The nightly backup loop and the restore drill (the 2026-12 review's Part 1).

One pass is: target guard, advisory lock, pre-prune, space check, ``backup()``
into the night's slot, verify, prune. Each pass that reaches a verdict writes
exactly one ``backup_run`` row; a manual ``kerp backup`` writes none, so the
``backup`` health check reads only runs that were scheduled.

**Why an advisory lock and not a file lock.** The target is a virtiofs bind on
macOS, where file locks are not reliable across containers. ``pg_try_advisory_lock``
is held on the owner connection, works across containers, and is released if the
process dies, so ``make backup-now`` during the 03:30 run exits with "a backup is
already running" instead of two runs writing one directory, and prune never runs
while the drill is reading.

**Why pre-prune.** A drive full at ``BACKUP_KEEP`` backups can never make room
for the next one if pruning only happens at the end. Each pass first prunes down
to ``BACKUP_KEEP - 1`` good slots (always keeping at least one, so a failure
never leaves the household with nothing), then checks space, then writes.

**Monthly backups.** Both prunes leave the newest good slot of each of the last
``BACKUP_KEEP_MONTHLY`` months alone, even when the drive is short of room: a
mistake noticed weeks later needs a backup from before it.

Nothing here puts a host path into the database or a log: the row carries the
slot's name, and every message about the target says "the backup drive".
"""

from __future__ import annotations

import asyncio
import shutil
import traceback
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.models import BackupRun
from app.services import backup_schedule as sched
from app.services.backup import (
    VerifyFailed,
    backup,
    media_files,
    receipt_files,
    redact,
    verify_backup,
)

log = get_logger(__name__)

# The target inside the container. The host path is Compose's business
# (BACKUP_PATH); the application never learns the drive's real name.
BACKUP_ROOT = Path("/backups")

# One constant for the whole pipeline, so a nightly run, `make backup-now` and
# the drill contend with one another rather than racing.
LOCK_KEY = 8_241_566_201_934_117


# The longest single sleep. A sleep does not count the time a Mac host spends
# asleep, so one long sleep would run late by exactly that much.
MAX_SLEEP_SECONDS = 900


@dataclass(frozen=True, slots=True)
class PassResult:
    """What one pass did. ``code`` is the row's code, or ``skipped`` (no row)."""

    code: str
    slot: str
    error: str | None = None
    size: int | None = None


class AlreadyRunning(Exception):
    """Another backup or drill holds the advisory lock."""


class TargetMissing(Exception):
    """The mounted target does not carry the marker file."""


class NotEnoughSpace(Exception):
    """Less free space on the target than the next backup needs."""


def _engine():
    return create_async_engine(get_settings().migration_database_url, poolclass=NullPool)


async def record(
    db: AsyncSession,
    *,
    kind: str,
    started_at: datetime,
    finished_at: datetime | None = None,
    status: str,
    code: str,
    path: str | None = None,
    counts: dict[str, Any] | None = None,
    size: int | None = None,
    error: str | None = None,
) -> None:
    """One row for one finished run. Insert-only; the table rejects anything else."""
    db.add(
        BackupRun(
            kind=kind,
            started_at=started_at,
            finished_at=finished_at or datetime.now(UTC),
            status=status,
            code=code,
            path=path,
            counts=counts,
            bytes=size,
            error=redact(error)[:2000] if error else None,
        )
    )
    await db.commit()


async def _target_missing_recorded(db: AsyncSession, slot: str) -> bool:
    """Whether this slot already has a `target_missing` row, so a container that
    restarts through a night with the drive away does not count it twice."""
    found = await db.execute(
        select(BackupRun.id).where(
            BackupRun.kind == "backup",
            BackupRun.code == "target_missing",
            BackupRun.path == slot,
        )
    )
    return found.first() is not None


async def _recorded_ok(db: AsyncSession, slot: str) -> bool:
    found = await db.execute(
        select(BackupRun.id).where(
            BackupRun.kind == "backup", BackupRun.code == "ok", BackupRun.path == slot
        )
    )
    return found.first() is not None


def _intact(slot: Path) -> bool:
    """Whether a backup already on the target still matches its manifest."""
    try:
        verify_backup(slot)
    except (VerifyFailed, KeyError, TypeError, OSError) as exc:
        log.warning("not kept as a month's backup", extra={"slot": slot.name, "why": str(exc)})
        return False
    return True


def _with_held(counts: dict[str, Any] | None, root: Path) -> dict[str, Any]:
    """A good run's counts plus what the target holds after it. The API cannot see
    the target, so the row is where Settings > System reads this."""
    settings = get_settings()
    held = sched.held(root, settings.backup_keep, settings.backup_keep_monthly)
    return {**(counts or {}), "held": held}


async def _recover(db: AsyncSession, path: Path) -> int | None:
    """Finish a slot whose run stopped between writing the manifest and its row.

    The manifest alone does not say the backup was checked. One that verifies gets
    the row it is missing, dated when it was made; its size is returned. One that
    does not is set aside, and None says the night still needs a backup.
    """
    try:
        manifest = verify_backup(path)
    except (VerifyFailed, KeyError, TypeError) as exc:
        log.warning("unfinished backup set aside", extra={"slot": path.name, "why": str(exc)})
        sched.keep_one_bad(path.parent, path)
        return None
    size = sched.dir_bytes(path)
    made = sched.manifest_created_at(path) or datetime.now(UTC)
    await record(
        db,
        kind="backup",
        started_at=made,
        finished_at=made,
        status="ok",
        code="ok",
        path=path.name,
        counts=_with_held(manifest.get("counts"), path.parent),
        size=size,
    )
    return size


async def _fallback_estimate(db: AsyncSession) -> int:
    """What a first backup will take: the database plus the files it copies."""
    settings = get_settings()
    size = int((await db.execute(text("SELECT pg_database_size(current_database())"))).scalar_one())
    for path in receipt_files(Path(settings.receipts_path)):
        size += path.stat().st_size
    for path in media_files(Path(settings.media_path)):
        size += path.stat().st_size
    return size


async def run_pipeline(db: AsyncSession, slot: str, *, root: Path = BACKUP_ROOT) -> dict[str, Any]:
    """Guard, prune, check space, back up, verify, prune. Raises on any failure.

    The caller holds the advisory lock and writes the row; this is the work.
    """
    settings = get_settings()
    if not sched.target_ready(root):
        raise TargetMissing
    # Pre-prune so a drive already holding BACKUP_KEEP backups can take the next
    # one; never below one, so a failure leaves the last good backup in place.
    monthly = sched.monthly_slots(root, settings.backup_keep_monthly, slot, _intact)
    sched.prune(root, max(settings.backup_keep - 1, 1), monthly)
    needed = sched.space_needed(root, await _fallback_estimate(db))
    free = shutil.disk_usage(root).free
    if free < needed:
        raise NotEnoughSpace(
            f"needs {needed // 1_000_000_000 + 1} GB, "
            f"{free // 1_000_000_000} GB free on the backup drive"
        )
    out = root / slot
    manifest = await backup(db, out, force=True)
    try:
        verify_backup(out)
    except VerifyFailed:
        sched.keep_one_bad(root, out)
        raise
    sched.prune(root, settings.backup_keep, monthly)
    return manifest


def _failure(exc: Exception) -> tuple[str, str]:
    """The row's code and message for a pass that raised."""
    if isinstance(exc, TargetMissing):
        return "target_missing", "backup drive not mounted: see docs/operations.md"
    if isinstance(exc, NotEnoughSpace):
        return "insufficient_space", str(exc)
    if isinstance(exc, VerifyFailed):
        return "verify_failed", str(exc)
    if isinstance(exc, ApiError) and exc.code == "backup_dump_failed":
        # pg_dump's own words are the only thing that says what went wrong.
        stderr = (exc.details or {}).get("stderr", "")
        return "dump_failed", redact(f"{exc.message} {stderr}".strip())
    return "unexpected", redact(f"{type(exc).__name__}: {exc}")


async def run_pass(*, root: Path = BACKUP_ROOT) -> PassResult:
    """One scheduled pass, with its row.

    Every failure is a row with a code, so the health check and the inbox row key
    on a value rather than on message text. A slot that holds a backup with its
    row is skipped and writes nothing: the night is already covered.
    """
    settings = get_settings()
    tz = ZoneInfo(settings.household_timezone)
    slot = sched.slot_serving(datetime.now(UTC), settings.backup_at, tz)
    started = datetime.now(UTC)
    engine = _engine()
    try:
        async with AsyncSession(engine) as db:
            locked = (
                await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})
            ).scalar_one()
            if not locked:
                raise AlreadyRunning
            try:
                if sched.has_manifest(root / slot):
                    if await _recorded_ok(db, slot):
                        log.info("backup slot already filled", extra={"slot": slot})
                        return PassResult("skipped", slot)
                    if sched.target_ready(root):
                        recovered = await _recover(db, root / slot)
                        if recovered is not None:
                            return PassResult("ok", slot, size=recovered)
                try:
                    manifest = await run_pipeline(db, slot, root=root)
                except Exception as exc:
                    code, error = _failure(exc)
                    if code == "unexpected":
                        log.error("backup failed\n%s", redact(traceback.format_exc()))
                    if code != "target_missing" or not await _target_missing_recorded(db, slot):
                        await record(
                            db,
                            kind="backup",
                            started_at=started,
                            status="failed",
                            code=code,
                            path=slot,
                            error=error,
                        )
                    return PassResult(code, slot, error)
                size = sched.dir_bytes(root / slot)
                await record(
                    db,
                    kind="backup",
                    started_at=started,
                    status="ok",
                    code="ok",
                    path=slot,
                    counts=_with_held(manifest.get("counts"), root),
                    size=size,
                )
                return PassResult("ok", slot, size=size)
            finally:
                await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    finally:
        await engine.dispose()


async def run_once(*, root: Path = BACKUP_ROOT) -> bool:
    """One pass; True when a backup was written."""
    return (await run_pass(root=root)).code == "ok"


async def sleep_until(due: datetime) -> None:
    """Wait for a wall-clock time in short steps, re-reading the clock each time."""
    # Waiting for a time of day, which no event announces.
    while (remaining := (due - datetime.now(UTC)).total_seconds()) > 0:  # noqa: ASYNC110
        await asyncio.sleep(min(remaining, MAX_SLEEP_SECONDS))


async def _catch_up_due(root: Path) -> bool:
    """Whether the newest backup on the target is over a day old (or absent)."""
    newest = sched.good_slots(root)
    created = sched.manifest_created_at(newest[0]) if newest else None
    return sched.needs_catch_up(root, datetime.now(UTC), created)


async def _unfinished(root: Path) -> bool:
    """Whether the current night's slot was written but never recorded, which is
    what a service that died in between leaves for its own restart to find."""
    settings = get_settings()
    slot = sched.slot_serving(
        datetime.now(UTC), settings.backup_at, ZoneInfo(settings.household_timezone)
    )
    if not sched.has_manifest(root / slot):
        return False
    engine = _engine()
    try:
        async with AsyncSession(engine) as db:
            return not await _recorded_ok(db, slot)
    finally:
        await engine.dispose()


async def loop(*, root: Path = BACKUP_ROOT) -> None:
    """Run every night at ``BACKUP_AT``, catching up a missed one at start.

    Disabled: idle, having said so once, so a deployment with no backup drive
    still comes up. A pass never raises out of the loop: an unexpected failure is
    a row with code ``unexpected``, a scrubbed trace on stdout, and another pass
    tomorrow. The service restarts ``unless-stopped``, so a crash is survivable
    either way.
    """
    settings = get_settings()
    if not settings.backup_enabled:
        log.info("nightly backups disabled (BACKUP_ENABLED=false); nothing scheduled")
        # Idle rather than exit, so the service is not a restart loop on a
        # deployment that has no backup drive.
        await asyncio.Event().wait()
        return
    tz = ZoneInfo(settings.household_timezone)
    log.info(
        "nightly backups scheduled",
        extra={"at": settings.backup_at, "timezone": settings.household_timezone},
    )
    try:
        if await _catch_up_due(root) or await _unfinished(root):
            log.info("no recent backup, or one left unfinished; catching up now")
            await run_once(root=root)
    except Exception:
        log.error("backup catch-up failed\n%s", redact(traceback.format_exc()))
    while True:
        await sleep_until(sched.next_run_at(datetime.now(UTC), settings.backup_at, tz))
        try:
            await run_once(root=root)
        except AlreadyRunning:
            log.info("a backup is already running; this pass does nothing")
        except Exception:
            # Never let one bad night end the loop.
            log.error("nightly backup pass failed\n%s", redact(traceback.format_exc()))
