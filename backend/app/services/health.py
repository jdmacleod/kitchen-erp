"""Health checks: database, migration head, model server, ingest queue depth,
the products helper, the nightly backup and free disk space.

The backup and disk checks are optional to running the app, so neither can be
``failed``: a failed check turns /health into a 503 (``api/health.py``), which
would break readiness loops. Their worst state is degraded.
"""

from __future__ import annotations

import asyncio
import ipaddress
import shutil
import socket
import time
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.schemas.health import Check, HealthOut

if TYPE_CHECKING:
    from app.models import BackupRun

_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


@cache
def _scripts() -> ScriptDirectory:
    """The build's migration scripts. They never change at runtime, and /health is
    polled, so they are read from disk once per process."""
    cfg = Config(str(_BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_ROOT / "alembic"))
    return ScriptDirectory.from_config(cfg)


def expected_migration_head() -> str | None:
    heads = _scripts().get_heads()
    return heads[0] if heads else None


# Each navigation section and the migration that built its tables. The client shows
# a section only when its feature is listed (docs/spec/09, "Phase gating"); a later
# phase adds its row here with the migration that introduces it.
FEATURE_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("catalog", "0003"),
    ("cook", "0042"),
    ("plan", "0050"),
    ("shop", "0005"),
)


def features(current_revision: str | None) -> list[str]:
    """The sections whose migrations the database has applied, in navigation order.

    Keyed to the database's revision rather than the build's head, so the list says
    what is actually migrated. An unknown or missing revision yields no features;
    the client then shows its Phase 1–2 defaults (D11).
    """
    if not current_revision:
        return []
    try:
        walk = _scripts().walk_revisions(base="base", head=current_revision)
        applied = {rev.revision for rev in walk}
    except CommandError:
        # A revision this build does not know, e.g. a newer database: say nothing
        # rather than guess. The migrations check already reports the mismatch.
        return []
    return [name for name, revision in FEATURE_MIGRATIONS if revision in applied]


async def check_database(db: AsyncSession) -> Check:
    started = time.perf_counter()
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        return Check(status="failed", detail={"error": type(exc).__name__})
    return Check(
        status="ok", detail={"latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    )


async def check_migrations(db: AsyncSession) -> Check:
    expected = expected_migration_head()
    try:
        current = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    except Exception as exc:
        return Check(status="failed", detail={"error": type(exc).__name__, "expected": expected})
    status = "ok" if current == expected else "failed"
    return Check(status=status, detail={"current": current, "expected": expected})


_DEFAULT_PORTS = {"http": 80, "https": 443}


async def model_server_address(base_url: str) -> str | None:
    """Where the model server is, as host:port, for the line on System.

    Credentials in the URL are never shown. A host given by name also shows the
    address it resolves to, since that is what an unreachable server is checked
    against; a lookup that fails, runs past the timeout, or refuses the name
    leaves the name alone.
    """
    try:
        parts = urlsplit(base_url)
        host, port = parts.hostname, parts.port or _DEFAULT_PORTS.get(parts.scheme)
    except ValueError:
        return None
    if not host:
        return None
    shown = f"[{host}]" if ":" in host else host
    address = f"{shown}:{port}" if port else shown
    try:
        ipaddress.ip_address(host)
        return address
    except ValueError:
        pass
    try:
        async with asyncio.timeout(get_settings().model_server_timeout_seconds):
            infos = await asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM
            )
    except (OSError, TimeoutError, UnicodeError):
        # UnicodeError: a label the IDNA codec refuses (over 63 characters, or
        # empty), which must not turn /health into a 500.
        return address
    ips = list(dict.fromkeys(str(info[4][0]) for info in infos))
    return f"{address} ({', '.join(ips)})" if ips else address


async def check_model_server() -> Check:
    settings = get_settings()
    url = settings.ollama_base_url.rstrip("/") + "/api/tags"
    timeout = settings.model_server_timeout_seconds
    summary = await model_server_address(settings.ollama_base_url)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url)
        if response.status_code != 200:
            return Check(
                status="degraded", detail={"http_status": response.status_code}, summary=summary
            )
        names = [m.get("name") for m in response.json().get("models", []) if isinstance(m, dict)]
        loaded = settings.llm_model in names or any(
            str(n).split(":")[0] == settings.llm_model.split(":")[0] for n in names
        )
        return Check(
            status="ok",
            detail={"model": settings.llm_model, "model_present": loaded},
            summary=summary,
        )
    except Exception as exc:
        return Check(
            status="degraded",
            detail={"error": type(exc).__name__, "model": settings.llm_model},
            summary=summary,
        )


async def check_ingest_queue(db: AsyncSession) -> Check:
    try:
        exists = (await db.execute(text("SELECT to_regclass('public.ingest_job')"))).scalar()
        if exists is None:
            return Check(status="ok", detail={"depth": 0, "note": "ingest not yet installed"})
        depth = (
            await db.execute(text("SELECT count(*) FROM ingest_job WHERE status = 'pending'"))
        ).scalar_one()
        return Check(status="ok", detail={"depth": int(depth)})
    except Exception as exc:
        return Check(status="failed", detail={"error": type(exc).__name__})


def check_product_adapters() -> Check:
    """Which retailer adapters loaded (04, 2M); a missing one degrades, never fails."""
    from app.services import plugins

    found = plugins.statuses()
    status = "ok" if all(s == "loaded" for s in found.values()) else "degraded"
    return Check(status=status, detail={"adapters": found})


# The helper asks for work about once a minute; ten quiet minutes means it stopped.
HELPER_QUIET = timedelta(minutes=10)


def _ago(moment: datetime, now: datetime) -> str:
    minutes = int((now - moment).total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 0)} min ago"
    hours = minutes // 60
    return f"{hours} h ago" if hours < 48 else f"{hours // 24} days ago"


async def check_lookup_helper(db: AsyncSession) -> Check:
    """Whether the products helper is asking for work: when its token was last used.
    Not set up is fine (it is optional); set up and quiet is degraded."""
    from app.models import ApiToken
    from app.services.lookups import HELPER_SCOPES

    try:
        rows = (
            await db.execute(
                select(ApiToken.scopes, ApiToken.last_used_at).where(ApiToken.revoked_at.is_(None))
            )
        ).all()
    except Exception as exc:
        return Check(status="failed", detail={"error": type(exc).__name__})
    used = [last for scopes, last in rows if set(scopes) & set(HELPER_SCOPES)]
    if not used:
        return Check(status="ok", detail={"configured": False}, summary="not set up")
    seen = max((u for u in used if u is not None), default=None)
    if seen is None:
        return Check(status="degraded", detail={"configured": True}, summary="never checked in")
    now = datetime.now(UTC)
    detail = {"configured": True, "last_seen": seen.isoformat()}
    if now - seen > HELPER_QUIET:
        return Check(status="degraded", detail=detail, summary=f"last checked in {_ago(seen, now)}")
    return Check(status="ok", detail=detail, summary=f"checked in {_ago(seen, now)}")


# A nightly backup is late once a night has been missed with room to spare, and
# overdue after a week. Two missed nights in a row mean the drive is still away.
# These thresholds are written down in docs/operations.md; the checks read them
# from here and nowhere else.
BACKUP_LATE = timedelta(hours=36)
BACKUP_OVERDUE = timedelta(days=7)

BACKUP_REASONS = {
    "target_missing": "backup drive not mounted",
    "insufficient_space": "not enough space on the backup drive",
    "dump_failed": "the database dump failed",
    "verify_failed": "the backup did not verify",
    "drill_failed": "the restore drill failed",
    "unexpected": "the backup run stopped unexpectedly",
}


def _backup_degraded(reason: str, detail: dict[str, Any], tail: str) -> Check:
    """The check in amber. ``detail.reason`` is the reason alone, for the inbox row,
    which says what to do itself and has no use for the drill or a pointer here."""
    see = ": see docs/operations.md" if reason == BACKUP_REASONS["target_missing"] else ""
    return Check(
        status="degraded",
        detail={**detail, "reason": reason},
        summary=f"{reason}{see}{tail}",
    )


def _gb(num_bytes: int) -> str:
    return f"{num_bytes / 1_000_000_000:.1f} GB"


def _backups_held(run: BackupRun) -> str:
    """How many backups the drive held after this run; runs from before that was
    recorded say nothing."""
    held = (run.counts or {}).get("held")
    if not held:
        return ""
    monthly = f" and {held['monthly']} monthly" if held["monthly"] else ""
    return f"; {held['nightly']} nightly{monthly} kept, oldest {held['oldest']}"


async def check_backup(db: AsyncSession) -> Check:
    """Whether the nightly backup is running (Part 1, 1.3).

    Never ``failed``: backups are optional to running the app, and a failed check
    turns /health into a 503, which would break readiness loops. Its worst state
    is degraded. Only ``kind = 'backup'`` rows decide the status; the latest
    drill is appended to the summary and never changes it.
    """
    from app.models import BackupRun

    settings = get_settings()
    if not settings.backup_enabled:
        return Check(status="ok", detail={"configured": False}, summary="not set up")
    try:
        runs = (
            (
                await db.execute(
                    select(BackupRun)
                    .where(BackupRun.kind == "backup")
                    .order_by(BackupRun.finished_at.desc())
                    .limit(2)
                )
            )
            .scalars()
            .all()
        )
        # The newest good backup, found on its own rather than hoped for among the
        # two newest rows: after two missed nights it is not in that window, and
        # the summary would say "no backup yet" while a week-old one sat there.
        newest_ok = (
            await db.execute(
                select(BackupRun)
                .where(BackupRun.kind == "backup", BackupRun.status == "ok")
                .order_by(BackupRun.finished_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        drill = (
            await db.execute(
                select(BackupRun)
                .where(BackupRun.kind == "drill")
                .order_by(BackupRun.finished_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    except Exception as exc:
        # Unlike check_lookup_helper, a missing table or an unreachable database
        # degrades rather than fails, so /health keeps answering 200.
        hint = {
            "UndefinedTable": "run kerp migrate",
            "ProgrammingError": "run kerp migrate",
        }.get(type(exc).__name__, "wait for the database")
        return Check(
            status="degraded",
            detail={"configured": True, "error": type(exc).__name__, "hint": hint},
            summary="backup status unavailable",
        )

    now = datetime.now(UTC)
    detail: dict[str, Any] = {"configured": True}
    tail = ""
    if drill is not None:
        tail = f"; last drill {drill.finished_at.date().isoformat()} {drill.status}"
        detail["last_drill"] = {
            "at": drill.finished_at.isoformat(),
            "status": drill.status,
            "code": drill.code,
        }

    latest = runs[0] if runs else None
    previous = runs[1] if len(runs) > 1 else None
    if latest is not None:
        detail["last_run"] = {
            "at": latest.finished_at.isoformat(),
            "status": latest.status,
            "code": latest.code,
        }

    # One missed night with a good backup behind it is the drive being unplugged,
    # not a broken backup (H1). Two in a row, and it is still away.
    #
    # The grace is bounded by how old that good backup is *now*, not by how long
    # before the failed row it was. Without that it never expires: the drive is
    # unplugged, one `target_missing` row is written, the service cannot start
    # again while the drive is away, so no further rows arrive and the check
    # would say "drive not mounted last night" and stay ok for as long as the
    # drive stayed out -- silent for exactly the weeks this feature exists to
    # make noisy.
    if (
        latest is not None
        and latest.code == "target_missing"
        and (previous is None or previous.code != "target_missing")
        and previous is not None
        and previous.status == "ok"
        and latest.finished_at - previous.finished_at < BACKUP_LATE
        and newest_ok is not None
        and now - newest_ok.finished_at < BACKUP_LATE
    ):
        return Check(status="ok", detail=detail, summary=f"drive not mounted last night{tail}")
    if newest_ok is None or now - newest_ok.finished_at > BACKUP_OVERDUE:
        # "No ok run in the last 7 days" includes never having run at all.
        if newest_ok is None and latest is None:
            return _backup_degraded("no backup yet", detail, tail)
        days = (now - newest_ok.finished_at).days if newest_ok else None
        said = f"no backup for {days} days" if days is not None else "no backup yet"
        return _backup_degraded(said, detail, tail)

    if latest is not None and latest.status == "failed":
        reason = BACKUP_REASONS.get(latest.code, "the backup run failed")
        return _backup_degraded(reason, detail, tail)

    size = f", {_gb(newest_ok.bytes)}" if newest_ok.bytes else ""
    summary = f"last backup {_ago(newest_ok.finished_at, now)}{size}"
    tail = f"{_backups_held(newest_ok)}{tail}"
    if now - newest_ok.finished_at > BACKUP_LATE:
        return _backup_degraded(summary, detail, tail)
    return Check(status="ok", detail=detail, summary=f"{summary}{tail}")


async def check_disk(db: AsyncSession) -> Check:
    """Free space where receipts and photos live (Part 1, 1.3).

    This is the host volume bound at /data, not Docker's VM disk where the
    database lives, so the database's own size is carried beside it and
    docs/operations.md names the VM disk as a known blind spot. Never failed.
    """
    settings = get_settings()
    try:
        usage = shutil.disk_usage(settings.receipts_path)
    except FileNotFoundError:
        # No /data mounted: a test run or a bare checkout, where there is no
        # receipts disk to report on and nothing for a person to do. Amber has to
        # keep meaning "look now", so this is not it. A deployment always binds
        # /data, and one that somehow did not would fail at the first upload,
        # which says it far more plainly than a health check could.
        return Check(status="ok", detail={"configured": False}, summary="not set up")
    except OSError as exc:
        return Check(
            status="degraded",
            detail={"error": type(exc).__name__},
            summary="disk usage unavailable",
        )
    detail: dict[str, Any] = {"free_bytes": usage.free, "total_bytes": usage.total}
    try:
        db_bytes = int(
            (await db.execute(text("SELECT pg_database_size(current_database())"))).scalar_one()
        )
        detail["database_bytes"] = db_bytes
        db_said = f", database {_gb(db_bytes)}"
    except Exception as exc:  # the free space is still worth reporting
        detail["database_error"] = type(exc).__name__
        db_said = ""
    said = f"{_gb(usage.free)} free on the receipts disk{db_said}"
    if usage.free < settings.disk_warn_gb * 1_000_000_000:
        return Check(
            status="degraded",
            detail=detail,
            summary=f"{said} — free space, or lower DISK_WARN_GB",
        )
    return Check(status="ok", detail=detail, summary=said)


async def health(db: AsyncSession) -> HealthOut:
    checks = {
        "database": await check_database(db),
        "migrations": await check_migrations(db),
        "model_server": await check_model_server(),
        "ingest_queue": await check_ingest_queue(db),
        "product_adapters": check_product_adapters(),
        "lookup_helper": await check_lookup_helper(db),
        "backup": await check_backup(db),
        "disk": await check_disk(db),
    }
    if any(c.status == "failed" for c in checks.values()):
        overall = "failed"
    elif any(c.status == "degraded" for c in checks.values()):
        overall = "degraded"
    else:
        overall = "ok"
    return HealthOut(status=overall, checks=checks)
