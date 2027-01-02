"""One pass of the nightly loop: what it writes, and what it refuses to write.

The pure scheduling decisions are in test_backup_schedule.py. These run the
pipeline itself against the suite's database, so they need pg_dump and a
writable target.

Every pass that reaches a verdict leaves exactly one `backup_run` row carrying a
code, because the health check and the inbox row key on that code rather than on
message text. The cases where it must leave *none* matter as much: a night
already covered, and a manual `kerp backup`.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import asyncpg
import pytest

from app.core.config import get_settings
from app.core.errors import ApiError
from app.services import backup_nightly
from app.services import backup_schedule as sched
from app.services.backup import backup
from app.services.backup_nightly import MAX_SLEEP_SECONDS, run_once, run_pass, sleep_until


@pytest.fixture
def target(tmp_path: Path, monkeypatch) -> Path:
    """A mounted, marked backup drive, with the deployment's files pointed
    somewhere empty so no real receipt or photo is ever copied into a test."""
    root = tmp_path / "backups"
    root.mkdir()
    (root / sched.MARKER_NAME).write_text("")
    for name in ("receipts", "media"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path / "receipts"))
    monkeypatch.setattr(get_settings(), "media_path", str(tmp_path / "media"))
    monkeypatch.setattr(get_settings(), "backup_keep", 7)
    monkeypatch.setattr(get_settings(), "backup_keep_monthly", 0)
    return root


def _today(root: Path) -> Path:
    tz = ZoneInfo(get_settings().household_timezone)
    return root / sched.slot_serving(datetime.now(UTC), get_settings().backup_at, tz)


async def _rows(owner_conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await owner_conn.fetch(
        "SELECT kind, status, code, path, bytes, counts FROM backup_run ORDER BY finished_at"
    )


# --- the happy pass ---------------------------------------------------------------------


async def test_a_good_pass_writes_one_ok_row_and_a_verifiable_backup(
    target: Path, owner_conn: asyncpg.Connection
):
    assert await run_once(root=target) is True

    slot = _today(target)
    assert sched.has_manifest(slot)
    rows = await _rows(owner_conn)
    assert len(rows) == 1
    assert (rows[0]["kind"], rows[0]["status"], rows[0]["code"]) == ("backup", "ok", "ok")
    assert rows[0]["path"] == slot.name
    assert rows[0]["bytes"] > 0
    # The row carries the manifest's counts, so the record says what was in it.
    assert rows[0]["counts"] is not None


async def test_the_night_is_not_backed_up_twice(target: Path, owner_conn: asyncpg.Connection):
    """A slot that already holds a manifest is skipped, and writes no row.

    This is what stops a container restart, or `make backup-now` after the
    nightly pass, from counting the same night again.
    """
    assert await run_once(root=target) is True
    assert await run_once(root=target) is False
    assert len(await _rows(owner_conn)) == 1


# --- the guards -------------------------------------------------------------------------


async def test_an_unmarked_target_is_refused(
    tmp_path: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    """No marker, no backup: the drive is away, or something else is mounted.

    Nothing is written to the target -- that is the whole point, since Docker
    will happily create a folder on whatever is mounted in its place.
    """
    root = tmp_path / "not-the-drive"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path))
    monkeypatch.setattr(get_settings(), "media_path", str(tmp_path))

    assert await run_once(root=root) is False

    rows = await _rows(owner_conn)
    assert len(rows) == 1
    assert (rows[0]["status"], rows[0]["code"]) == ("failed", "target_missing")
    assert sched.good_slots(root) == []


async def test_a_night_with_the_drive_away_is_counted_once(
    tmp_path: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    """At most one `target_missing` row per slot.

    The service restarts `unless-stopped`, so without this a container that
    restarted a few times overnight would look like several missed nights and
    trip the two-in-a-row rule on its own.
    """
    root = tmp_path / "not-the-drive"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "receipts_path", str(tmp_path))
    monkeypatch.setattr(get_settings(), "media_path", str(tmp_path))

    for _ in range(3):
        assert await run_once(root=root) is False

    rows = await _rows(owner_conn)
    assert len(rows) == 1


async def test_too_little_space_is_refused_before_anything_is_written(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    """The space check runs before `backup()`, so a full drive writes nothing."""
    real = shutil.disk_usage

    def almost_full(path):
        usage = real(path)
        return type(usage)(usage.total, usage.total, 1024)

    monkeypatch.setattr(backup_nightly.shutil, "disk_usage", almost_full)

    assert await run_once(root=target) is False

    rows = await _rows(owner_conn)
    assert len(rows) == 1
    assert (rows[0]["status"], rows[0]["code"]) == ("failed", "insufficient_space")
    assert not sched.has_manifest(_today(target))


# --- what must not write a row ------------------------------------------------------------


async def test_a_manual_backup_writes_no_row(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    """`kerp backup` is not a scheduled run.

    The `backup` health check reads these rows to say whether the nightly backup
    is happening; a hand-run backup counting towards that would let a quiet
    schedule look healthy.
    """
    from app.core.db import get_sessionmaker

    async with get_sessionmaker()() as db:
        await backup(db, target / "by-hand")

    assert (target / "by-hand" / "manifest.json").is_file()
    assert await _rows(owner_conn) == []


# --- pruning, against a real target ---------------------------------------------------------


async def test_a_pass_prunes_to_backup_keep(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    """Pre-prune makes room, and the final prune leaves BACKUP_KEEP good slots.

    A drive already holding BACKUP_KEEP backups could never take the next one if
    pruning only happened at the end.
    """
    monkeypatch.setattr(get_settings(), "backup_keep", 3)
    for day in (20, 21, 22, 23):
        old = target / f"2026-12-{day}"
        old.mkdir()
        (old / "manifest.json").write_text('{"format": "kitchen-erp-backup/1"}')

    assert await run_once(root=target) is True

    kept = [p.name for p in sched.good_slots(target)]
    assert len(kept) == 3
    assert _today(target).name in kept
    assert (target / sched.MARKER_NAME).is_file()


def _month_ends(root: Path) -> list[str]:
    """A good backup at the end of each of the three months before tonight's."""
    night = date.fromisoformat(_today(root).name)
    names = []
    for _ in range(3):
        night = night.replace(day=1) - timedelta(days=1)
        names.append(night.isoformat())
        (root / night.isoformat()).mkdir()
        (root / night.isoformat() / "manifest.json").write_text(
            '{"format": "kitchen-erp-backup/1"}'
        )
    return names


async def test_a_pass_keeps_one_a_month_and_records_what_is_held(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    monkeypatch.setattr(get_settings(), "backup_keep", 1)
    monkeypatch.setattr(get_settings(), "backup_keep_monthly", 2)
    ends = _month_ends(target)

    assert await run_once(root=target) is True

    assert [p.name for p in sched.good_slots(target)] == [_today(target).name, *ends[:2]]
    counts = json.loads((await _rows(owner_conn))[0]["counts"])
    assert counts["held"] == {"nightly": 1, "monthly": 2, "oldest": ends[1]}


async def test_a_half_written_backup_is_not_kept_for_the_month(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    """A run that dies while writing its manifest leaves one that does not parse."""
    monkeypatch.setattr(get_settings(), "backup_keep", 1)
    monkeypatch.setattr(get_settings(), "backup_keep_monthly", 1)
    assert await run_once(root=target) is True
    last = date.fromisoformat(_today(target).name).replace(day=1) - timedelta(days=1)
    good, torn = target / (last - timedelta(days=1)).isoformat(), target / last.isoformat()
    _today(target).rename(good)
    torn.mkdir()
    (torn / "manifest.json").write_text('{"format": "kitch')

    await run_pass(root=target)

    assert [p.name for p in sched.good_slots(target)] == [_today(target).name, good.name]


async def test_a_full_drive_keeps_its_monthly_backups(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    monkeypatch.setattr(get_settings(), "backup_keep", 1)
    monkeypatch.setattr(get_settings(), "backup_keep_monthly", 3)
    ends = _month_ends(target)
    monkeypatch.setattr(sched, "space_needed", lambda *_: 10**18)

    assert (await run_pass(root=target)).code == "insufficient_space"

    assert [p.name for p in sched.good_slots(target)] == ends


# --- how a pass reports ---------------------------------------------------------------------


async def test_a_failed_dump_keeps_what_pg_dump_said(
    target: Path, owner_conn: asyncpg.Connection, monkeypatch
):
    async def failing(*args, **kwargs):
        raise ApiError(500, "backup_dump_failed", "pg_dump failed.", {"stderr": "disk quota"})

    monkeypatch.setattr(backup_nightly, "backup", failing)

    result = await run_pass(root=target)

    assert result.code == "dump_failed"
    row = await owner_conn.fetchrow("SELECT code, error FROM backup_run")
    assert (row["code"], row["error"]) == ("dump_failed", "pg_dump failed. disk quota")


async def test_a_night_already_covered_is_not_a_failure(
    target: Path, owner_conn: asyncpg.Connection
):
    """`make backup-now` after the nightly run says so and exits 0."""
    assert (await run_pass(root=target)).code == "ok"
    assert (await run_pass(root=target)).code == "skipped"


async def test_the_wait_is_cut_into_short_sleeps(monkeypatch):
    """A sleeping Mac host stops the timer but not the clock, so the loop re-reads
    the clock instead of trusting one long sleep."""
    slept: list[float] = []
    clock = [datetime(2026, 12, 27, 1, 0, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0]

    async def host_sleeps_for_an_hour(seconds: float) -> None:
        slept.append(seconds)
        clock[0] += timedelta(hours=1)

    monkeypatch.setattr(backup_nightly, "datetime", Clock)
    monkeypatch.setattr(asyncio, "sleep", host_sleeps_for_an_hour)

    await sleep_until(datetime(2026, 12, 27, 3, 30, tzinfo=UTC))

    assert slept == [MAX_SLEEP_SECONDS] * 3


# --- a run that stopped before its row ------------------------------------------------------


async def _unrecorded_backup(slot: Path) -> None:
    """What a run leaves when it dies after the manifest: the files, and no row."""
    from app.core.db import get_sessionmaker

    async with get_sessionmaker()() as db:
        await backup(db, slot)


async def test_an_unrecorded_backup_is_checked_and_gets_its_row(
    target: Path, owner_conn: asyncpg.Connection
):
    slot = _today(target)
    await _unrecorded_backup(slot)
    assert await backup_nightly._unfinished(target) is True

    assert (await run_pass(root=target)).code == "ok"

    [row] = await owner_conn.fetch("SELECT code, path, finished_at FROM backup_run")
    assert (row["code"], row["path"]) == ("ok", slot.name)
    # Dated when the backup was made, not when it was found.
    assert row["finished_at"] == sched.manifest_created_at(slot)
    assert await backup_nightly._unfinished(target) is False
    assert (await run_pass(root=target)).code == "skipped"


async def test_an_unrecorded_backup_that_is_damaged_is_made_again(
    target: Path, owner_conn: asyncpg.Connection
):
    slot = _today(target)
    await _unrecorded_backup(slot)
    (slot / "db.dump").write_bytes(b"cut short")

    assert (await run_pass(root=target)).code == "ok"

    assert (target / f"{slot.name}{sched.BAD_SUFFIX}").is_dir()
    assert (slot / "db.dump").read_bytes() != b"cut short"
    assert [r["code"] for r in await _rows(owner_conn)] == ["ok"]
