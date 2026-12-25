"""Health checks: database, migration head, model server, ingest queue depth."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.schemas.health import Check, HealthOut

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


async def health(db: AsyncSession) -> HealthOut:
    checks = {
        "database": await check_database(db),
        "migrations": await check_migrations(db),
        "model_server": await check_model_server(),
        "ingest_queue": await check_ingest_queue(db),
        "product_adapters": check_product_adapters(),
        "lookup_helper": await check_lookup_helper(db),
    }
    if any(c.status == "failed" for c in checks.values()):
        overall = "failed"
    elif any(c.status == "degraded" for c in checks.values()):
        overall = "degraded"
    else:
        overall = "ok"
    return HealthOut(status=overall, checks=checks)
