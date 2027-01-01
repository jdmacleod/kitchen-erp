"""The restore drill: prove a backup restores, without touching this deployment.

A backup nobody has restored is a hope, not a backup. The drill takes the newest
backup on the target (or a named one), restores its dump into a throwaway
database on a separate server, and checks four things that a hash alone cannot:

1. every table's row count matches the manifest;
2. every receipt and photo file hashes correctly **in place on the drive** --
   files are never copied back, so a drill cannot fill the internal disk;
3. the restored database's migration revision equals this build's head, because
   a restore that needs a migration first is not a restore you can rely on;
4. the runtime role can actually read it, after `core/grants.py` is re-applied
   -- the dump carries no privileges, so a restore without grants looks fine to
   the owner and is useless to the application.

It restores onto `drill-db`, whose data directory lives on the backup drive:
a full copy of the database must never land on the internal disk the live one
is on. `make backup-drill` (tools/backup_drill.py) starts that server, and stops
it and deletes its data directory afterwards even if the drill crashed.

One `backup_run` row of kind `drill` is written per run. The `backup` health
check shows the latest drill's date and result in its summary and never lets it
change the status: a failed drill is a thing to investigate, not a reason to
call the backup itself broken.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.grants import APP_ROLE
from app.core.grants import statements as grant_statements
from app.core.logging import get_logger
from app.services import backup_schedule as sched
from app.services.backup import (
    VerifyFailed,
    all_table_counts,
    database_revision,
    read_manifest,
    redact,
    split_credentials,
    subprocess_env,
    verify_dump,
    verify_files,
)
from app.services.backup_nightly import (
    BACKUP_ROOT,
    LOCK_KEY,
    AlreadyRunning,
    TargetMissing,
    record,
)
from app.services.health import expected_migration_head

log = get_logger(__name__)

DRILL_DATABASE = "kerp_drill"


@dataclass(slots=True)
class DrillResult:
    """What the drill found. `ok` only when nothing below it has anything to say."""

    source: str
    ok: bool = False
    files_checked: int = 0
    count_mismatches: list[tuple[str, int, int]] = field(default_factory=list)
    revision_expected: str | None = None
    revision_found: str | None = None
    smoke_error: str | None = None
    failure: str | None = None

    def lines(self) -> list[str]:
        """The report, failures first and each naming what differed."""
        out = [f"drill of {self.source}: {'PASS' if self.ok else 'FAIL'}"]
        if self.failure:
            out.append(f"  {self.failure}")
        for table, expected, actual in self.count_mismatches:
            out.append(f"  {table}: manifest says {expected}, restored has {actual}")
        if self.revision_expected != self.revision_found:
            out.append(
                f"  migration revision: backup is at {self.revision_found or 'none'}, "
                f"this build's head is {self.revision_expected or 'none'} "
                "(a restore would need a migration first)"
            )
        if self.smoke_error:
            out.append(f"  the runtime role could not read the restore: {self.smoke_error}")
        if self.ok:
            out.append(f"  {self.files_checked} file(s) hashed in place on the backup drive")
        return out


def _with_database(url: str, name: str) -> str:
    return make_url(url).set(database=name).render_as_string(hide_password=False)


async def _run_sql_on(url: str, statements: tuple[str, ...]) -> None:
    """Statements on a dedicated AUTOCOMMIT connection (CREATE/DROP DATABASE need one)."""
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as raw:
            conn = await raw.execution_options(isolation_level="AUTOCOMMIT")
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def _restore_into(dump: Path, url: str) -> str | None:
    """`pg_restore` the dump into the drill database. The error, or None."""
    import asyncio

    dsn, password = split_credentials(url)
    process = await asyncio.create_subprocess_exec(
        "pg_restore",
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        "--dbname",
        dsn,
        str(dump),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=subprocess_env(password),
    )
    _, stderr = await process.communicate()
    if process.returncode != 0:
        return redact(stderr.decode(errors="replace"))[-500:]
    return None


async def _ensure_role(url: str, role: str) -> None:
    """The runtime role, when the server lacks it.

    Roles belong to the server, not to a dump, so the throwaway server starts
    without this one and every grant to it would fail.
    """
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            found = await conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
            )
            exists = found.first() is not None
    finally:
        await engine.dispose()
    if not exists:
        await _run_sql_on(url, (f'CREATE ROLE "{role}" NOLOGIN',))


async def _smoke(url: str) -> str | None:
    """Read the restore as the runtime role. The exception class, or None.

    `SET ROLE` gives up the owner's rights for the query, so this proves the
    grants were re-applied, which is what a restore most easily gets wrong.
    """
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text(f'SET ROLE "{APP_ROLE}"'))
            await db.execute(text("SELECT count(*) FROM product"))
    except Exception as exc:
        return type(exc).__name__
    finally:
        await engine.dispose()
    return None


async def drill(src: Path | None = None, *, root: Path = BACKUP_ROOT) -> DrillResult:
    """Restore the newest backup (or `src`) into the drill database and check it."""
    settings = get_settings()
    if not settings.drill_database_url:
        return DrillResult(source="-", failure="no drill server configured (DRILL_DATABASE_URL)")
    if not sched.target_ready(root):
        raise TargetMissing
    chosen = src or next(iter(sched.good_slots(root)), None)
    if chosen is None:
        return DrillResult(source="-", failure="no backup with a manifest on the backup drive")

    result = DrillResult(source=chosen.name)
    try:
        manifest = read_manifest(chosen)
        verify_dump(chosen, manifest)
        result.files_checked = verify_files(chosen, manifest)
    except VerifyFailed as exc:
        result.failure = str(exc)
        return result

    server = settings.drill_database_url
    target = _with_database(server, DRILL_DATABASE)
    await _run_sql_on(
        server,
        (
            f'DROP DATABASE IF EXISTS "{DRILL_DATABASE}" WITH (FORCE)',
            f'CREATE DATABASE "{DRILL_DATABASE}"',
        ),
    )
    try:
        failed = await _restore_into(chosen / manifest["dump"]["file"], target)
        if failed:
            result.failure = f"pg_restore failed: {failed}"
            return result
        engine = create_async_engine(target, poolclass=NullPool)
        try:
            async with AsyncSession(engine) as db:
                restored = await all_table_counts(db)
                result.revision_found = await database_revision(db)
        finally:
            await engine.dispose()
        result.revision_expected = expected_migration_head()
        # A backup from before the manifest listed every table has the headline counts.
        expected_counts = manifest.get("tables") or manifest.get("counts") or {}
        for table, expected in expected_counts.items():
            actual = restored.get(table)
            if actual != expected:
                result.count_mismatches.append(
                    (table, expected, actual if actual is not None else -1)
                )
        # The dump restores without privileges, so the runtime role has none until
        # these are re-applied; `kerp restore` does the same thing for real.
        await _ensure_role(server, APP_ROLE)
        await _run_sql_on(target, grant_statements())
        result.smoke_error = await _smoke(target)
        result.ok = (
            not result.count_mismatches
            and not result.smoke_error
            and result.revision_found == result.revision_expected
        )
    finally:
        # Always drop it: the drive holds backups, not a spare database.
        await _run_sql_on(server, (f'DROP DATABASE IF EXISTS "{DRILL_DATABASE}" WITH (FORCE)',))
    return result


async def run_drill(src: Path | None = None, *, root: Path = BACKUP_ROOT) -> DrillResult:
    """One drill, under the pipeline's lock, with its `backup_run` row."""
    settings = get_settings()
    started = datetime.now(UTC)
    engine = create_async_engine(settings.migration_database_url, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            locked = (
                await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})
            ).scalar_one()
            if not locked:
                raise AlreadyRunning
            try:
                try:
                    result = await drill(src, root=root)
                except TargetMissing:
                    result = DrillResult(
                        source="-", failure="backup drive not mounted: see docs/operations.md"
                    )
                    await record(
                        db,
                        kind="drill",
                        started_at=started,
                        status="failed",
                        code="target_missing",
                        error=result.failure,
                    )
                    return result
                except Exception as exc:
                    # The drill server failing is a failed drill, not a missing one.
                    log.error("drill failed\n%s", redact(traceback.format_exc()))
                    result = DrillResult(
                        source=src.name if src else "-",
                        failure=redact(f"{type(exc).__name__}: {exc}")[:500],
                    )
                await record(
                    db,
                    kind="drill",
                    started_at=started,
                    status="ok" if result.ok else "failed",
                    code="ok" if result.ok else "drill_failed",
                    path=result.source if result.source != "-" else None,
                    counts={"files_checked": result.files_checked},
                    error=None if result.ok else "; ".join(result.lines()[1:])[:2000],
                )
                return result
            finally:
                await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    finally:
        await engine.dispose()


__all__ = ["DRILL_DATABASE", "DrillResult", "drill", "run_drill"]
