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

Nothing here puts a host path into the database or a log: the row carries the
slot's name, and every message about the target says "the backup drive".
"""

from __future__ import annotations

import asyncio
import shutil
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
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
            finished_at=datetime.now(UTC),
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
    sched.prune(root, max(settings.backup_keep - 1, 1))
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
    sched.prune(root, settings.backup_keep)
    return manifest


async def run_once(*, kind: str = "backup", root: Path = BACKUP_ROOT) -> bool:
    """One scheduled pass, with its row. True when a backup was written.

    Every failure is a row with a code, so the health check and the inbox row key
    on a value rather than on message text. A slot that already holds a manifest
    is skipped silently and writes nothing: the night is already covered.
    """
    settings = get_settings()
    tz = ZoneInfo(settings.household_timezone)
    slot = sched.slot_for(datetime.now(UTC), tz)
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
                    log.info("backup slot already filled", extra={"slot": slot})
                    return False
                try:
                    manifest = await run_pipeline(db, slot, root=root)
                except TargetMissing:
                    if not await _target_missing_recorded(db, slot):
                        await record(
                            db,
                            kind=kind,
                            started_at=started,
                            status="failed",
                            code="target_missing",
                            path=slot,
                            error="backup drive not mounted: see docs/operations.md",
                        )
                    return False
                except NotEnoughSpace as exc:
                    await record(
                        db,
                        kind=kind,
                        started_at=started,
                        status="failed",
                        code="insufficient_space",
                        path=slot,
                        error=str(exc),
                    )
                    return False
                except VerifyFailed as exc:
                    await record(
                        db,
                        kind=kind,
                        started_at=started,
                        status="failed",
                        code="verify_failed",
                        path=slot,
                        error=str(exc),
                    )
                    return False
                except Exception as exc:
                    code = "dump_failed" if "dump" in type(exc).__name__.lower() else "unexpected"
                    detail = getattr(exc, "code", None)
                    if detail == "backup_dump_failed":
                        code = "dump_failed"
                    await record(
                        db,
                        kind=kind,
                        started_at=started,
                        status="failed",
                        code=code,
                        path=slot,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                    log.exception("backup failed", extra={"slot": slot, "code": code})
                    return False
                await record(
                    db,
                    kind=kind,
                    started_at=started,
                    status="ok",
                    code="ok",
                    path=slot,
                    counts=manifest.get("counts"),
                    size=sched.dir_bytes(root / slot),
                )
                return True
            finally:
                await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    finally:
        await engine.dispose()


async def _catch_up_due(root: Path) -> bool:
    """Whether the newest backup on the target is over a day old (or absent)."""
    import json

    newest = sched.good_slots(root)
    created = None
    if newest:
        try:
            raw = json.loads((newest[0] / "manifest.json").read_text())
            created = datetime.fromisoformat(raw["created_at"])
        except (OSError, ValueError, KeyError):
            created = None
    return sched.needs_catch_up(root, datetime.now(UTC), created)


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
        if await _catch_up_due(root):
            log.info("no recent backup; catching up now")
            await run_once(root=root)
    except Exception:
        log.error("backup catch-up failed\n%s", redact(traceback.format_exc()))
    while True:
        now = datetime.now(UTC)
        due = sched.next_run_at(now, settings.backup_at, tz)
        # Recomputed each pass from the wall clock rather than one long sleep, so
        # a clock change or a suspended container settles on the next pass.
        await asyncio.sleep(max((due - now).total_seconds(), 1))
        try:
            await run_once(root=root)
        except AlreadyRunning:
            log.info("a backup is already running; this pass does nothing")
        except Exception:
            # Never let one bad night end the loop.
            log.error("nightly backup pass failed\n%s", redact(traceback.format_exc()))
