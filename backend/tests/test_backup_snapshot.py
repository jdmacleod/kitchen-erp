"""A backup agrees with itself: one snapshot for the dump, the counts and the files.

The worker keeps writing while `pg_dump` runs. Counts read afterwards would claim
rows the dump does not hold, and a drill of a healthy backup would then fail.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import asyncpg
import pytest

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.services import backup as backup_service
from app.services.backup import VerifyFailed, backup, split_credentials, subprocess_env


@pytest.fixture
def files(tmp_path: Path, monkeypatch) -> Path:
    for name in ("receipts", "media"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(get_settings(), f"{name}_path", str(tmp_path / name))
    return tmp_path


def _insert_receipt(user: uuid.UUID, path: str) -> str:
    return (
        "INSERT INTO receipt_document (id, sha256, image_path, mime, bytes, uploaded_by) "
        f"VALUES ('{uuid.uuid4()}', '{uuid.uuid4().hex}', '{path}', 'image/png', 3, '{user}')"
    )


def _run(*args: str) -> str:
    dsn, password = split_credentials(get_settings().migration_database_url)
    done = subprocess.run(  # noqa: S603
        [arg if arg != "DSN" else dsn for arg in args],
        check=True,
        capture_output=True,
        text=True,
        env=subprocess_env(password),
    )
    return done.stdout


async def test_a_receipt_added_during_the_dump_is_in_neither_the_dump_nor_the_counts(
    files: Path, admin_client, owner_conn: asyncpg.Connection, monkeypatch
):
    user = await owner_conn.fetchval("SELECT id FROM app_user LIMIT 1")
    (files / "receipts" / "before.png").write_bytes(b"one")
    await owner_conn.execute(_insert_receipt(user, "before.png"))
    real = backup_service._dump

    def dump_while_the_worker_writes(dump: Path, snapshot: str) -> None:
        _run("psql", "DSN", "-v", "ON_ERROR_STOP=1", "-c", _insert_receipt(user, "during.png"))
        real(dump, snapshot)

    monkeypatch.setattr(backup_service, "_dump", dump_while_the_worker_writes)
    async with get_sessionmaker()() as db:
        manifest = await backup(db, files / "out")

    assert await owner_conn.fetchval("SELECT count(*) FROM receipt_document") == 2
    assert manifest["counts"]["receipt_document"] == 1
    dump = str(files / "out" / "db.dump")
    held = _run("pg_restore", "--data-only", "--table=receipt_document", "--file=-", dump)
    assert "before.png" in held
    assert "during.png" not in held


async def test_a_missing_file_the_database_refers_to_fails_the_backup(
    files: Path, admin_client, owner_conn: asyncpg.Connection
):
    """A hole in the disk must not become a backup that looks whole."""
    user = await owner_conn.fetchval("SELECT id FROM app_user LIMIT 1")
    await owner_conn.execute(_insert_receipt(user, "gone.png"))

    async with get_sessionmaker()() as db:
        with pytest.raises(VerifyFailed, match=r"1 file\(s\) .* missing: gone\.png"):
            await backup(db, files / "out")

    assert not (files / "out" / "manifest.json").exists()


async def test_a_discarded_upload_needs_no_file(
    files: Path, admin_client, owner_conn: asyncpg.Connection
):
    """Discarding deletes the file and keeps the row (#652). Any other still needs its own."""
    user = await owner_conn.fetchval("SELECT id FROM app_user LIMIT 1")
    for name in ("thrown-away.png", "kept.png"):
        await owner_conn.execute(_insert_receipt(user, name))
    for name, status in (("thrown-away.png", "discarded"), ("kept.png", "done")):
        await owner_conn.execute(
            "INSERT INTO ingest_job (id, receipt_document_id, status, stage) "
            "SELECT gen_random_uuid(), id, $2, 'captured' FROM receipt_document "
            "WHERE image_path = $1",
            name,
            status,
        )

    async with get_sessionmaker()() as db:
        with pytest.raises(VerifyFailed, match=r"1 file\(s\) .* missing: kept\.png"):
            await backup(db, files / "out")
        (files / "receipts" / "kept.png").write_bytes(b"one")
        manifest = await backup(db, files / "out")

    assert manifest["counts"]["receipt_document"] == 2
    backup_service.verify_backup(files / "out")


async def test_a_file_tidied_away_during_the_copy(files: Path, admin_client, monkeypatch):
    """The photo jobs delete an old file once its new path is committed. One that no
    row refers to is skipped; one the snapshot refers to fails the backup."""
    root = files / "receipts"
    kept, gone = root / "kept.png", root / "stale.png"
    kept.write_bytes(b"one")
    copied = backup_service._copy_tree([kept, gone], [kept], root, files / "out")
    assert [entry["path"] for entry in copied] == ["kept.png"]
    with pytest.raises(VerifyFailed, match=r"missing: stale\.png"):
        backup_service._copy_tree([kept], [gone], root, files / "out")


async def test_every_table_is_counted_but_not_an_extensions(admin_client, owner_conn):
    async with get_sessionmaker()() as db:
        counts = await backup_service.all_table_counts(db)
    assert counts["app_user"] == await owner_conn.fetchval("SELECT count(*) FROM app_user") > 0
    assert {"ingredient", "price_norm", "alembic_version", "backup_run"} <= set(counts)
    assert "spatial_ref_sys" not in counts
