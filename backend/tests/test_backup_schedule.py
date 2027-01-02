"""The nightly backup's scheduling rules, with a fake clock and temporary directories.

No database and no subprocesses: these are the decisions the loop makes before it
touches anything, so they are tested where a wrong answer is cheap to see. The
pipeline itself, which needs Postgres, is tested in `test_backup_nightly.py`.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.services import backup_schedule as sched

TZ = ZoneInfo("America/Los_Angeles")


def _slot(root: Path, name: str, *, manifest: bool = True, created: str | None = None) -> Path:
    slot = root / name
    slot.mkdir(parents=True, exist_ok=True)
    (slot / "db.dump").write_bytes(b"x" * 10)
    if manifest:
        body = {"created_at": created or f"{name}T03:30:00+00:00"}
        (slot / "manifest.json").write_text(json.dumps(body))
    return slot


# --- when the next run is ---------------------------------------------------------------


def test_next_run_is_today_when_the_time_has_not_passed() -> None:
    now = datetime(2026, 12, 27, 1, 0, tzinfo=TZ)
    assert sched.next_run_at(now, "03:30", TZ) == datetime(2026, 12, 27, 3, 30, tzinfo=TZ)


def test_next_run_is_tomorrow_once_the_time_has_passed() -> None:
    now = datetime(2026, 12, 27, 5, 0, tzinfo=TZ)
    assert sched.next_run_at(now, "03:30", TZ) == datetime(2026, 12, 28, 3, 30, tzinfo=TZ)


def test_next_run_at_the_exact_minute_waits_for_tomorrow() -> None:
    # Strictly after `now`, so a pass that finishes inside its own minute does not
    # immediately schedule itself again.
    now = datetime(2026, 12, 27, 3, 30, tzinfo=TZ)
    assert sched.next_run_at(now, "03:30", TZ).day == 28


def test_a_local_time_that_does_not_exist_runs_at_the_next_minute_that_does() -> None:
    # 2027-03-14: the clock jumps 02:00 -> 03:00, so 02:30 never happens.
    now = datetime(2027, 3, 13, 23, 0, tzinfo=TZ)
    due = sched.next_run_at(now, "02:30", TZ)
    assert (due.hour, due.minute) == (3, 0)
    assert due.date().isoformat() == "2027-03-14"


def test_an_ambiguous_local_time_runs_once_at_the_first_occurrence() -> None:
    # 2027-11-07: 01:30 happens twice. fold=0 is the first, still on PDT (-07:00).
    now = datetime(2027, 11, 6, 23, 0, tzinfo=TZ)
    due = sched.next_run_at(now, "01:30", TZ)
    assert due.fold == 0
    assert due.utcoffset() == timedelta(hours=-7)


@pytest.mark.parametrize("bad", ["", "3:30pm", "24:00", "03:60", "nope", "-1:00"])
def test_a_malformed_backup_at_is_refused(bad: str) -> None:
    # One sentence for every bad value, numeric or not.
    with pytest.raises(ValueError, match="BACKUP_AT must be HH:MM"):
        sched.parse_at(bad)


# --- which directory a run fills --------------------------------------------------------


def test_the_slot_is_named_for_the_local_date_of_the_night_it_serves() -> None:
    # 03:30 local on the 27th is 11:30 UTC the same day; a run just after midnight
    # UTC on the 28th still belongs to the 27th locally.
    assert sched.slot_for(datetime(2026, 12, 27, 11, 30, tzinfo=UTC), TZ) == "2026-12-27"
    assert sched.slot_for(datetime(2026, 12, 28, 3, 0, tzinfo=UTC), TZ) == "2026-12-27"


@pytest.mark.parametrize(
    ("hour", "minute", "slot"),
    [(0, 30, "2026-12-26"), (3, 29, "2026-12-26"), (3, 30, "2026-12-27"), (12, 0, "2026-12-27")],
)
def test_a_run_before_backup_at_serves_the_night_before(hour: int, minute: int, slot: str) -> None:
    """`make backup-now` at half past midnight must not fill the coming night's slot:
    the 03:30 run would find it taken and skip."""
    now = datetime(2026, 12, 27, hour, minute, tzinfo=TZ)
    assert sched.slot_serving(now, "03:30", TZ) == slot


def test_only_date_named_directories_holding_a_manifest_count_as_backups(tmp_path: Path) -> None:
    _slot(tmp_path, "2026-12-25")
    _slot(tmp_path, "2026-12-26", manifest=False)  # a run that failed partway
    _slot(tmp_path, "2026-12-27")
    (tmp_path / sched.MARKER_NAME).write_text("")
    (tmp_path / "notes").mkdir()
    (tmp_path / ".Spotlight-V100").mkdir()

    assert [p.name for p in sched.good_slots(tmp_path)] == ["2026-12-27", "2026-12-25"]
    assert [p.name for p in sched.slot_dirs(tmp_path)] == [
        "2026-12-27",
        "2026-12-26",
        "2026-12-25",
    ]


def test_a_missing_target_has_no_slots(tmp_path: Path) -> None:
    assert sched.good_slots(tmp_path / "not-mounted") == []


# --- the marker -------------------------------------------------------------------------


def test_the_target_is_only_ready_with_its_marker(tmp_path: Path) -> None:
    assert sched.target_ready(tmp_path) is False
    (tmp_path / sched.MARKER_NAME).write_text("")
    assert sched.target_ready(tmp_path) is True


# --- pruning ----------------------------------------------------------------------------


def test_prune_keeps_the_newest_good_backups_and_deletes_failed_ones(tmp_path: Path) -> None:
    for day in range(20, 27):
        _slot(tmp_path, f"2026-12-{day}")
    _slot(tmp_path, "2026-12-19", manifest=False)

    deleted = sched.prune(tmp_path, 3)

    assert [p.name for p in sched.good_slots(tmp_path)] == [
        "2026-12-26",
        "2026-12-25",
        "2026-12-24",
    ]
    # Every older good one, and the manifest-less directory whatever its age.
    assert "2026-12-19" in deleted


def test_prune_never_touches_the_marker_or_anything_that_is_not_a_slot(tmp_path: Path) -> None:
    _slot(tmp_path, "2026-12-27")
    (tmp_path / sched.MARKER_NAME).write_text("")
    (tmp_path / ".Spotlight-V100").mkdir()
    (tmp_path / "2026-12-26.bad").mkdir()
    (tmp_path / "readme.txt").write_text("hello")

    sched.prune(tmp_path, 1)

    assert (tmp_path / sched.MARKER_NAME).is_file()
    assert (tmp_path / ".Spotlight-V100").is_dir()
    assert (tmp_path / "2026-12-26.bad").is_dir()
    assert (tmp_path / "readme.txt").is_file()


def test_prune_always_keeps_at_least_one_backup(tmp_path: Path) -> None:
    _slot(tmp_path, "2026-12-27")
    sched.prune(tmp_path, 0)
    assert len(sched.good_slots(tmp_path)) == 1


# --- one a month --------------------------------------------------------------------------


def _nights(root: Path, first: date, count: int) -> list[str]:
    return [_slot(root, (first + timedelta(days=n)).isoformat()).name for n in range(count)]


def _any(slot: Path) -> bool:
    return True


def _run_nights(root: Path, nights: list[str], keep: int, months: int) -> None:
    """The two prunes of each night's pass, around writing that night's slot."""
    for night in nights:
        monthly = sched.monthly_slots(root, months, night, _any)
        sched.prune(root, max(keep - 1, 1), monthly)
        _slot(root, night)
        sched.prune(root, keep, monthly)


def _hundred_nights() -> list[str]:
    return [(date(2026, 11, 3) + timedelta(days=n)).isoformat() for n in range(100)]


def _names(root: Path) -> list[str]:
    return [p.name for p in sched.good_slots(root)]


def test_a_hundred_nights_leave_a_week_and_the_last_night_of_three_months(tmp_path: Path) -> None:
    nights = _hundred_nights()  # to 2027-02-10, across a new year
    _run_nights(tmp_path, nights, keep=7, months=3)

    months = ["2027-01-31", "2026-12-31", "2026-11-30"]
    assert _names(tmp_path) == [*reversed(nights[-7:]), *months]
    assert sched.held(tmp_path, 7, 3) == {
        "nightly": 7,
        "monthly": 3,
        "oldest": "2026-11-30",
    }


def test_with_no_months_pruning_is_as_it_was(tmp_path: Path) -> None:
    nights = _hundred_nights()
    _run_nights(tmp_path, nights, keep=7, months=0)
    assert _names(tmp_path) == list(reversed(nights[-7:]))


def test_a_month_with_no_good_backup_is_skipped_not_replaced(tmp_path: Path) -> None:
    for name in ("2026-09-30", "2026-10-31", "2026-12-31"):
        _slot(tmp_path, name)
    _slot(tmp_path, "2026-11-30", manifest=False)
    (tmp_path / "2026-11-29.bad").mkdir()
    ((tmp_path / "2026-11-29.bad") / "manifest.json").write_text("{}")

    monthly = sched.monthly_slots(tmp_path, 3, "2027-01-15", _any)

    assert monthly == {"2026-12-31", "2026-10-31"}  # not September in November's place
    sched.prune(tmp_path, 1, monthly)
    assert _names(tmp_path) == ["2026-12-31", "2026-10-31"]
    assert not (tmp_path / "2026-11-30").exists()


def test_a_months_backup_that_does_not_check_out_gives_way_to_one_that_does(
    tmp_path: Path,
) -> None:
    _nights(tmp_path, date(2026, 12, 29), 3)  # the 31st stopped while writing

    def intact(slot: Path) -> bool:
        return slot.name != "2026-12-31"

    assert sched.monthly_slots(tmp_path, 1, "2027-01-01", intact) == {"2026-12-30"}
    # Nothing that checks out, or only one left: keep what there is.
    assert sched.monthly_slots(tmp_path, 1, "2027-01-01", lambda _: False) == {"2026-12-31"}
    sched.prune(tmp_path, 1)
    assert sched.monthly_slots(tmp_path, 1, "2027-01-01", intact) == {"2026-12-31"}


def test_a_months_backup_among_the_nightly_ones_counts_once(tmp_path: Path) -> None:
    _nights(tmp_path, date(2026, 12, 28), 7)  # to 2027-01-03
    monthly = sched.monthly_slots(tmp_path, 3, "2027-01-03", _any)

    assert monthly == {"2026-12-31"}
    assert sched.prune(tmp_path, 7, monthly) == []
    assert sched.held(tmp_path, 7, 3) == {
        "nightly": 7,
        "monthly": 0,
        "oldest": "2026-12-28",
    }


# --- a backup that did not verify ---------------------------------------------------------


def test_a_failed_slot_is_kept_as_bad_and_replaces_an_older_bad(tmp_path: Path) -> None:
    (tmp_path / "2026-12-25.bad").mkdir()
    slot = _slot(tmp_path, "2026-12-27")

    spoiled = sched.keep_one_bad(tmp_path, slot)

    assert spoiled.name == "2026-12-27.bad"
    assert spoiled.is_dir()
    assert not (tmp_path / "2026-12-25.bad").exists()  # only one is kept
    assert not slot.exists()
    # Outside the date pattern, so it is never counted or pruned as a backup.
    assert sched.good_slots(tmp_path) == []


# --- catching up ---------------------------------------------------------------------------


def test_catch_up_is_due_with_no_backups_at_all(tmp_path: Path) -> None:
    assert sched.needs_catch_up(tmp_path, datetime.now(UTC), None) is True


def test_catch_up_is_due_when_the_newest_backup_is_over_a_day_old(tmp_path: Path) -> None:
    _slot(tmp_path, "2026-12-25")
    now = datetime(2026, 12, 27, 4, 0, tzinfo=UTC)
    stale = now - timedelta(hours=30)
    assert sched.needs_catch_up(tmp_path, now, stale) is True


def test_catch_up_is_not_due_when_last_night_was_backed_up(tmp_path: Path) -> None:
    _slot(tmp_path, "2026-12-27")
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    assert sched.needs_catch_up(tmp_path, now, now - timedelta(hours=8)) is False


def test_catch_up_is_due_when_the_manifest_cannot_be_read(tmp_path: Path) -> None:
    # A present but unreadable manifest must not read as fresh. This walks the
    # path the loop walks -- read the date, then decide -- rather than passing
    # None straight in, which would only restate the test above.
    slot = tmp_path / "2026-12-27"
    slot.mkdir()
    (slot / "manifest.json").write_text("{truncated")
    created = sched.manifest_created_at(slot)
    assert created is None
    assert sched.needs_catch_up(tmp_path, datetime.now(UTC), created) is True


def test_age_comes_from_the_manifest_not_the_directory_name(tmp_path: Path) -> None:
    slot = _slot(tmp_path, "2026-12-27", created="2026-12-27T11:30:00+00:00")
    assert sched.manifest_created_at(slot) == datetime(2026, 12, 27, 11, 30, tzinfo=UTC)


def test_an_unreadable_manifest_has_no_date(tmp_path: Path) -> None:
    slot = tmp_path / "2026-12-27"
    slot.mkdir()
    (slot / "manifest.json").write_text("{not json")
    assert sched.manifest_created_at(slot) is None
    (slot / "manifest.json").write_text('{"format": "kitchen-erp-backup/1"}')
    assert sched.manifest_created_at(slot) is None


# --- space ------------------------------------------------------------------------------


def test_space_needed_is_the_newest_backup_plus_a_tenth(tmp_path: Path) -> None:
    slot = _slot(tmp_path, "2026-12-27")
    (slot / "db.dump").write_bytes(b"x" * 1000)
    needed = sched.space_needed(tmp_path, fallback_bytes=1)
    assert needed > 1000
    assert needed == int(sched.dir_bytes(slot) * 1.1)


def test_space_needed_falls_back_to_the_callers_estimate_on_a_first_run(tmp_path: Path) -> None:
    (tmp_path / sched.MARKER_NAME).write_text("")
    assert sched.space_needed(tmp_path, fallback_bytes=1_000_000) == 1_100_000
