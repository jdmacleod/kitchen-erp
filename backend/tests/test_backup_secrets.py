"""CAP4: the database password never leaves through a backup's error path.

A failing `pg_dump` is the one moment a backup is most likely to hand its
connection string to something that keeps it: an exception message, a row, a
health summary, an inbox row, a log line. These check the places it could go.

No database is needed for most of this -- the point is what the code does with
strings -- but the suite's connection is used where a row is involved.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app.core.config import get_settings
from app.core.errors import ApiError
from app.services import backup as backup_service
from app.services.backup import backup, redact, split_credentials, subprocess_env

# A distinctive string to look for in every place a failure could carry it.
# Named for what it is here -- a marker -- rather than tripping S105 with a noqa.
MARKER = "hunter2-not-a-real-credential"
DSN = f"postgresql+asyncpg://kerp_owner:{MARKER}@db:5432/kerp"


def test_the_password_comes_out_of_the_dsn_and_into_the_environment():
    dsn, password = split_credentials(DSN)
    assert password == MARKER
    assert MARKER not in dsn
    # The user name stays: only the password moves.
    assert "kerp_owner@db:5432/kerp" in dsn
    assert dsn.startswith("postgresql://")
    env = subprocess_env(password)
    assert env is not None and env["PGPASSWORD"] == MARKER


@pytest.mark.parametrize(
    ("written", "real"),
    [("p%40ss%2Fw", "p@ss/w"), ("a/b+c=", "a/b+c="), ("100%25", "100%")],
)
def test_the_tools_get_the_password_the_app_connects_with(written: str, real: str):
    """Escaped in the URL, or a generated one with a slash: SQLAlchemy reads both."""
    dsn, password = split_credentials(f"postgresql+asyncpg://kerp%40home:{written}@db:5432/kerp")
    assert password == real
    # The user name stays escaped once, not twice.
    assert dsn == "postgresql://kerp%40home@db:5432/kerp"


def test_a_dsn_without_a_password_needs_no_environment():
    dsn, password = split_credentials("postgresql+asyncpg://kerp_owner@db:5432/kerp")
    assert password is None
    assert dsn == "postgresql://kerp_owner@db:5432/kerp"
    assert subprocess_env(None) is None


@pytest.mark.parametrize(
    "message",
    [
        f"connection to postgresql://kerp_owner:{MARKER}@db:5432/kerp failed",
        f"could not connect: postgres://u:{MARKER}@127.0.0.1:5433/kerp",
        f"pg_dump: error: postgresql+asyncpg://kerp_owner:{MARKER}@db:5432/kerp is unreachable",
    ],
)
def test_credentials_in_a_message_are_replaced(message: str):
    cleaned = redact(message)
    assert MARKER not in cleaned
    assert "***:***@" in cleaned
    # What went wrong still reads: only the credentials go.
    assert "pg_dump" in cleaned or "connect" in cleaned


def test_redaction_leaves_ordinary_text_alone():
    plain = "pg_dump: error: connection to server at db (172.18.0.2), port 5432 failed"
    assert redact(plain) == plain


async def test_a_failing_dump_reports_without_the_password(tmp_path: Path, monkeypatch):
    """The whole point of `check=False`: `CalledProcessError` carries the argv.

    With `check=True` the raised error quotes the entire command line, which is
    where the DSN sits. The code reads the return code itself so the failure can
    be reported as a redacted stderr tail instead.
    """
    from app.core.db import get_sessionmaker

    password = urlsplit(get_settings().migration_database_url).password
    assert password
    monkeypatch.setattr(backup_service, "receipt_files", lambda root: [])
    monkeypatch.setattr(backup_service, "media_files", lambda root: [])

    def failing_dump(args, **kwargs):
        # The worst a tool could do: quote a URL with the password in it.
        assert password not in " ".join(args)
        return subprocess.CompletedProcess(
            args,
            1,
            "",
            f"pg_dump: error: {get_settings().migration_database_url}: no route to host",
        )

    monkeypatch.setattr(backup_service.subprocess, "run", failing_dump)
    async with get_sessionmaker()() as db:
        with pytest.raises(ApiError) as caught:
            await backup(db, tmp_path)

    assert caught.value.code == "backup_dump_failed"
    whole = f"{caught.value.message} {caught.value.details}"
    assert password not in whole
    assert "no route to host" in whole


async def test_a_failing_dump_writes_no_backup(tmp_path: Path, monkeypatch):
    """A failed dump must not leave a directory that later reads as a backup.

    `backup()` creates the directory before pg_dump runs, so the manifest is what
    distinguishes a real backup from a run that died -- and prune deletes a
    date-named directory without one.
    """
    from app.core.db import get_sessionmaker

    monkeypatch.setattr(backup_service, "receipt_files", lambda root: [])
    monkeypatch.setattr(backup_service, "media_files", lambda root: [])
    monkeypatch.setattr(
        backup_service.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, "", "pg_dump: error: boom"),
    )
    async with get_sessionmaker()() as db:
        with pytest.raises(ApiError):
            await backup(db, tmp_path)
    assert not (tmp_path / "manifest.json").exists()
