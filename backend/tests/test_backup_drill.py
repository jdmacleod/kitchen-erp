"""The restore drill, end to end against a real database.

A backup nobody has restored is a hope, not a backup — so the drill is the part
of this feature that has to work, and the part most easily believed without
evidence.

The drill reads its server from `DRILL_DATABASE_URL`, so these point it at the
suite's own Postgres: it creates `kerp_drill` there, restores into it, and drops
it again. That exercises everything except where the data physically lands (a
Compose property, checked by `make check-compose-env` instead).

The step worth the most here is the smoke query. The dump restores without
privileges, so a restore that nobody read back as the runtime role looks perfect
to the owner and is useless to the application.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import asyncpg
import pytest

from app.core.config import get_settings
from app.services import backup_drill
from app.services import backup_schedule as sched
from app.services.backup import backup
from app.services.backup_drill import DRILL_DATABASE, drill


@pytest.fixture
def drilled(tmp_path: Path, monkeypatch) -> Path:
    """A marked target holding one real backup, with the drill pointed at the
    suite's own server."""
    root = tmp_path / "backups"
    root.mkdir()
    (root / sched.MARKER_NAME).write_text("")
    for name in ("receipts", "media"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path / "receipts"))
    monkeypatch.setattr(get_settings(), "media_path", str(tmp_path / "media"))
    # The same server the suite runs on; the drill creates and drops its own
    # database there, so nothing of the suite's is touched.
    monkeypatch.setattr(get_settings(), "drill_database_url", os.environ["MIGRATION_DATABASE_URL"])
    return root


async def _one_backup(root: Path) -> Path:
    from app.core.db import get_sessionmaker

    slot = root / "2026-12-27"
    async with get_sessionmaker()() as db:
        await backup(db, slot)
    return slot


async def test_a_real_backup_drills_clean(drilled: Path, owner_conn):
    """Counts match, files hash, the revision agrees, and the runtime role can read it."""
    await _one_backup(drilled)

    result = await drill(root=drilled)

    assert result.ok is True, result.lines()
    assert result.source == "2026-12-27"
    assert result.count_mismatches == []
    assert result.revision_found == result.revision_expected
    # The step a restore most easily gets wrong: grants are re-applied and the
    # runtime role really can read the result.
    assert result.smoke_error is None
    assert "PASS" in result.lines()[0]
    # And the throwaway database is gone again.
    assert (
        await owner_conn.fetchval(
            "SELECT count(*) FROM pg_database WHERE datname = $1", DRILL_DATABASE
        )
        == 0
    )


async def test_a_revision_gap_is_a_failure(drilled: Path, monkeypatch):
    """A backup you must migrate before using is not one to lean on in a hurry."""
    await _one_backup(drilled)
    monkeypatch.setattr(backup_drill, "expected_migration_head", lambda: "9999")

    result = await drill(root=drilled)

    assert result.ok is False
    assert result.revision_expected == "9999"
    assert result.revision_found != "9999"
    assert any("migration revision" in line for line in result.lines())
    assert any("would need a migration first" in line for line in result.lines())


async def test_rows_missing_from_any_table_fail(drilled: Path):
    """Not only the headline tables: a lost user or ingredient is a loss too."""
    slot = await _one_backup(drilled)
    manifest = json.loads((slot / "manifest.json").read_text())
    assert {"app_user", "ingredient", "product", "unit"} <= set(manifest["tables"])
    assert "spatial_ref_sys" not in manifest["tables"]
    manifest["tables"]["ingredient"] += 1
    (slot / "manifest.json").write_text(json.dumps(manifest))

    result = await drill(root=drilled)

    assert result.ok is False
    [(table, expected, actual)] = result.count_mismatches
    assert (table, expected - actual) == ("ingredient", 1)


async def test_a_tampered_receipt_fails_before_anything_is_restored(drilled: Path):
    """Files are checked first, so a bad backup never reaches the database."""
    slot = await _one_backup(drilled)
    (slot / "receipts").mkdir(exist_ok=True)
    manifest = json.loads((slot / "manifest.json").read_text())
    manifest["receipts"] = [{"path": "ghost.png", "sha256": "0" * 64, "bytes": 3}]
    (slot / "manifest.json").write_text(json.dumps(manifest))

    result = await drill(root=drilled)

    assert result.ok is False
    assert "ghost.png is missing from the backup" in (result.failure or "")


async def test_an_unreadable_dump_fails(drilled: Path):
    slot = await _one_backup(drilled)
    (slot / "db.dump").write_bytes(b"not an archive")

    result = await drill(root=drilled)

    assert result.ok is False
    # The manifest's hash no longer matches, which is caught before pg_restore.
    assert result.failure is not None


async def test_no_backup_on_the_drive_says_so(drilled: Path):
    result = await drill(root=drilled)
    assert result.ok is False
    assert result.failure == "no backup with a manifest on the backup drive"


async def test_no_drill_server_says_so(drilled: Path, monkeypatch):
    """Without a drill server there is nowhere to restore, and the drill says that
    rather than appearing to pass."""
    await _one_backup(drilled)
    monkeypatch.setattr(get_settings(), "drill_database_url", "")

    result = await drill(root=drilled)

    assert result.ok is False
    assert "no drill server configured" in (result.failure or "")


async def test_an_unmarked_target_is_refused(tmp_path: Path, monkeypatch):
    """The marker guards the drill as it guards a backup."""
    from app.services.backup_nightly import TargetMissing

    root = tmp_path / "not-the-drive"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "drill_database_url", os.environ["MIGRATION_DATABASE_URL"])
    with pytest.raises(TargetMissing):
        await drill(root=root)


async def test_a_drill_writes_its_own_run_row(drilled: Path, owner_conn):
    """`run_drill` records one row of kind `drill`, which the backup check shows in
    its summary and never lets change its status."""
    from app.services.backup_drill import run_drill

    await _one_backup(drilled)

    result = await run_drill(root=drilled)

    assert result.ok is True, result.lines()
    rows = await owner_conn.fetch("SELECT kind, status, code FROM backup_run")
    assert len(rows) == 1
    assert (rows[0]["kind"], rows[0]["status"], rows[0]["code"]) == ("drill", "ok", "ok")


async def test_the_runtime_role_is_created_where_the_server_lacks_it(
    owner_conn: asyncpg.Connection,
):
    """`drill-db` starts with no roles but its owner; the suite's server has them all,
    so without this the drill passes here and fails on every real run."""
    url = os.environ["MIGRATION_DATABASE_URL"]
    exists = "SELECT count(*) FROM pg_roles WHERE rolname = 'kerp_drill_probe'"
    try:
        for _ in range(2):  # a second drill finds it there
            await backup_drill._ensure_role(url, "kerp_drill_probe")
            assert await owner_conn.fetchval(exists) == 1
    finally:
        await owner_conn.execute('DROP ROLE IF EXISTS "kerp_drill_probe"')


async def test_a_broken_drill_server_is_a_recorded_failure(
    drilled: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    await _one_backup(drilled)

    async def refuse(*args):
        raise ConnectionRefusedError("no server")

    monkeypatch.setattr(backup_drill, "_run_sql_on", refuse)

    result = await backup_drill.run_drill(root=drilled)

    assert result.ok is False
    row = await owner_conn.fetchrow("SELECT kind, code, error FROM backup_run")
    assert (row["kind"], row["code"]) == ("drill", "drill_failed")
    assert "ConnectionRefusedError" in row["error"]
