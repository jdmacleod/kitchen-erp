"""When the nightly backup runs, which directory it fills, and what gets pruned.

Pure apart from reading directory names: no database, no subprocesses, so the
scheduling rules can be tested with a fake clock and temporary directories.

A slot is one night's backup, named by the **local date of the scheduled time it
serves** (``2026-12-27``), not by when the run happened: a run that starts at
03:30 and finishes at 03:41 fills the same slot as one delayed to 04:00, and a
catch-up run started at noon still fills the night it is making up. Age is
measured from the manifest's ``created_at``, never from the name, so a slot
whose name says one thing and whose contents say another is read by its contents.

Daylight saving, in ``HOUSEHOLD_TIMEZONE``:

- a nonexistent local time (spring forward: 02:30 where the clock jumps 02:00 to
  03:00) runs at the next minute that does exist;
- an ambiguous one (fall back: 01:30 happening twice) runs once, at the first
  occurrence, which is what ``fold=0`` already means.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# A slot directory. Prune looks at these and nothing else, so the marker file,
# a `<date>.bad` directory and anything the operating system leaves on the drive
# (`.Spotlight-V100`, `.Trashes`) are never candidates for deletion.
SLOT_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# The file that says a mounted directory really is the backup target, created
# once by hand. Without it a run records "backup drive not mounted" and writes
# nothing: an unmounted bind can otherwise look like an empty drive, and Docker
# will happily create a folder on whatever is mounted in its place.
MARKER_NAME = ".kerp-backup-target"

# A verify failure keeps the directory for inspection under this suffix. At most
# one is kept; an older one is deleted when a new one appears.
BAD_SUFFIX = ".bad"

# A backup older than this at start-up means a night was missed, so the loop
# catches up rather than waiting for the next scheduled time.
CATCH_UP_AFTER = timedelta(hours=24)


def parse_at(at: str) -> tuple[int, int]:
    """``"03:30"`` as (hour, minute).

    Every rejection carries the same sentence, including a value that is not a
    number at all: an operator who set ``BACKUP_AT=9pm`` is served by "must be
    HH:MM in 24-hour time", not by "invalid literal for int() with base 10".
    """
    hours, _, minutes = at.partition(":")
    try:
        hour, minute = int(hours), int(minutes)
    except ValueError as exc:
        raise ValueError(f"BACKUP_AT must be HH:MM in 24-hour time, not {at!r}") from exc
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"BACKUP_AT must be HH:MM in 24-hour time, not {at!r}")
    return hour, minute


def _exists_locally(moment: datetime) -> bool:
    """Whether a local wall-clock time exists at all (it does not, in the gap a
    spring-forward transition skips)."""
    return (
        moment.utcoffset()
        == moment.astimezone(ZoneInfo("UTC")).astimezone(moment.tzinfo).utcoffset()
    )


def next_run_at(now: datetime, at: str, tz: ZoneInfo) -> datetime:
    """The next moment the backup is due, strictly after ``now``.

    Recomputed from the wall clock on every pass rather than slept through in one
    long sleep, so a suspended or re-scheduled container does not wake up owing a
    run it can no longer place.
    """
    hour, minute = parse_at(at)
    local = now.astimezone(tz)
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    # Spring forward: walk to the first minute that exists.
    for _ in range(180):
        if _exists_locally(candidate):
            return candidate
        candidate += timedelta(minutes=1)
    return candidate


def slot_for(scheduled: datetime, tz: ZoneInfo) -> str:
    """The directory name for the night this run serves."""
    return scheduled.astimezone(tz).date().isoformat()


def slot_serving(now: datetime, at: str, tz: ZoneInfo) -> str:
    """The slot a pass started ``now`` fills: the latest scheduled run already due.

    Between midnight and ``BACKUP_AT`` that is still yesterday's. Taking today's
    would fill tonight's slot early, and the scheduled run would then skip it.
    """
    local = now.astimezone(tz)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    today = next_run_at(midnight - timedelta(minutes=1), at, tz)
    if today.astimezone(UTC) > now.astimezone(UTC):
        return (local.date() - timedelta(days=1)).isoformat()
    return slot_for(now, tz)


def slot_dirs(root: Path) -> list[Path]:
    """Every date-named directory on the target, newest name first."""
    if not root.is_dir():
        return []
    found = [p for p in root.iterdir() if p.is_dir() and SLOT_NAME.match(p.name)]
    return sorted(found, key=lambda p: p.name, reverse=True)


def has_manifest(slot: Path) -> bool:
    return (slot / "manifest.json").is_file()


def good_slots(root: Path) -> list[Path]:
    """Slots that actually hold a backup, newest first.

    ``backup()`` creates the directory before ``pg_dump`` writes into it, so a
    date-named directory without a manifest is a run that failed partway, never a
    backup to keep or to count.
    """
    return [p for p in slot_dirs(root) if has_manifest(p)]


def target_ready(root: Path) -> bool:
    return (root / MARKER_NAME).is_file()


def dir_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def monthly_slots(
    root: Path, months: int, night: str, intact: Callable[[Path], bool]
) -> frozenset[str]:
    """The newest good slot of each of the ``months`` calendar months before the
    month of ``night``, the slot being filled.

    Slots are named for local dates, so the months are the household's. A month
    with no good backup is skipped, and no older month takes its place.

    A manifest alone does not say a backup was checked: a run can die between the
    two. So while a month still has several, the newest that is ``intact`` is the
    one to keep. The last one left is never checked again, nor given up.
    """
    year, month = int(night[:4]), int(night[5:7])
    good = good_slots(root)
    found = set()
    for _ in range(months):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        slots = [p for p in good if p.name.startswith(f"{year:04d}-{month:02d}-")]
        if slots:
            best = slots[0] if len(slots) == 1 else next(filter(intact, slots), slots[0])
            found.add(best.name)
    return frozenset(found)


def held(root: Path, keep: int, months: int) -> dict[str, Any]:
    """What the target holds after a prune: nightly and monthly backups, and the oldest's night.
    A month's backup that is still among the nightly ones counts as nightly."""
    names = [p.name for p in good_slots(root)]
    by_month = min(max(len(names) - max(keep, 1), 0), max(months, 0))
    return {
        "nightly": len(names) - by_month,
        "monthly": by_month,
        "oldest": names[-1] if names else None,
    }


def prune(root: Path, keep: int, monthly: frozenset[str] = frozenset()) -> list[str]:
    """Keep the newest ``keep`` good slots and those named in ``monthly``; delete
    the rest and every failed one.

    Returns the names deleted. Only date-named directories are considered, so the
    marker and anything else on the drive are untouched. A directory without a
    manifest is deleted whatever its age: it holds no backup.
    """
    if keep < 1:
        keep = 1
    deleted = []
    kept = 0
    for slot in slot_dirs(root):
        if has_manifest(slot):
            kept += 1
            if kept <= keep or slot.name in monthly:
                continue
        shutil.rmtree(slot, ignore_errors=True)
        deleted.append(slot.name)
    return deleted


def keep_one_bad(root: Path, slot: Path) -> Path:
    """Set a failed slot aside as ``<date>.bad``, replacing any older one.

    Outside the date pattern, so it is never counted as a backup nor pruned as
    one, and kept so a person can see what went wrong.
    """
    for older in root.glob(f"*{BAD_SUFFIX}"):
        if older.is_dir():
            shutil.rmtree(older, ignore_errors=True)
    spoiled = root / f"{slot.name}{BAD_SUFFIX}"
    slot.rename(spoiled)
    return spoiled


def manifest_created_at(slot: Path) -> datetime | None:
    """A slot's `created_at` as the manifest records it, or None when unreadable.

    Age is read from here rather than from the directory's name: a slot filled
    late, or renamed, must not read as fresh.
    """
    try:
        raw = json.loads((slot / "manifest.json").read_text())
        return datetime.fromisoformat(raw["created_at"])
    except (OSError, ValueError, KeyError):
        return None


def needs_catch_up(root: Path, now: datetime, manifest_created_at) -> bool:
    """Whether the newest backup is old enough that a night was missed.

    Age comes from the manifest's ``created_at``, read by the caller, not from
    the directory's name: a slot filled late, or renamed, must not read as fresh.
    """
    if not good_slots(root):
        return True  # nothing with a manifest at all
    if manifest_created_at is None:
        return True
    return now - manifest_created_at > CATCH_UP_AFTER


def space_needed(root: Path, fallback_bytes: int) -> int:
    """Bytes a run should find free: the newest backup plus a tenth, or on the
    first run the caller's estimate (database plus receipts and photos) plus a
    tenth. Each backup is a full copy, so the drive needs about
    ``BACKUP_KEEP + BACKUP_KEEP_MONTHLY + 1`` times that; ``docs/operations.md``
    states the multiplier."""
    newest = good_slots(root)
    basis = dir_bytes(newest[0]) if newest else fallback_bytes
    return int(basis * 1.1)
