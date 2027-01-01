"""Which build this is: the arguments `make up` passes, else what the image recorded.

Compose cannot run git, so a plain `docker compose up --build` passes no build
arguments. The image build then reads the checked-out commit itself
(`docker/git-commit.sh`) and leaves it, with the build time, in `RECORD_DIR`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.core.config import DEV_VERSION, UNKNOWN_COMMIT

RECORD_DIR = Path("/etc/kerp-build")

# The image build sees the commit but not whether the tree had uncommitted changes.
UNVERIFIED = "-unverified"


@dataclass(frozen=True)
class BuildIdentity:
    version: str
    commit: str
    built_at: datetime | None


def _recorded(name: str) -> str | None:
    try:
        return (RECORD_DIR / name).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None  # not running from the image


def _built_at() -> datetime | None:
    try:
        return datetime.fromisoformat(_recorded("built-at") or "")
    except ValueError:
        return None


def build_identity(version: str, commit: str) -> BuildIdentity:
    """The arguments win; the recorded commit only fills in for a missing one."""
    if commit == UNKNOWN_COMMIT:
        found = _recorded("commit")
        if found and found != UNKNOWN_COMMIT:
            version, commit = f"{found}{UNVERIFIED}", found
    return BuildIdentity(version=version, commit=commit, built_at=_built_at())


def version_line() -> str:
    """The build identity, read straight from the environment.

    Deliberately not through `Settings`: `database_url` and `migration_database_url`
    are declared without defaults, so constructing settings raises `ValidationError`
    when they are unset. A version check that needs a configured database is not a
    version check — the first thing an operator runs on a container that will not
    start is `kerp --version`.
    """
    build = build_identity(
        os.environ.get("BUILD_VERSION", DEV_VERSION),
        os.environ.get("BUILD_COMMIT", UNKNOWN_COMMIT),
    )
    return f"kitchen-erp {build.version} ({build.commit})"
