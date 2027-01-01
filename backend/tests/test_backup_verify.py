"""What `verify_backup` catches, and what it must never do.

A backup is only worth the checks that prove it. These cover each thing the
verify step claims: the manifest parses, the dump is the file it says it is and
an archive `pg_restore` can read, and every receipt and photo hashes correctly
**in place on the target** -- never copied back, so a verify cannot fill the
deployment's own disk.

No database: `verify_backup` reads files and runs `pg_restore --list`.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from app.services.backup import (
    VerifyFailed,
    sha256_of,
    split_credentials,
    subprocess_env,
    verify_backup,
)


def _good_backup(root: Path) -> Path:
    """A directory that passes: a real custom-format dump and two hashed files."""
    slot = root / "2026-12-27"
    (slot / "receipts").mkdir(parents=True)
    (slot / "media" / "originals").mkdir(parents=True)
    receipt = slot / "receipts" / "slip.png"
    receipt.write_bytes(b"\x89PNG not-a-real-receipt")
    photo = slot / "media" / "originals" / "tin.jpg"
    photo.write_bytes(b"\xff\xd8 not-a-real-photo")

    # A genuine archive, so `pg_restore --list` has something to read: a
    # schema-only dump of the suite's own database. Built here rather than
    # committed, so the fixture cannot drift from the pg_dump in the image -- and
    # pointed at a real database, because pg_dump with no connection would fail
    # and skip these tests, which is worse than not having them.
    dump = slot / "db.dump"
    dsn, password = split_credentials(os.environ["MIGRATION_DATABASE_URL"])
    # Same two suppressions the production call carries: a fixed argv, and
    # pg_dump found on PATH because that is where the api image puts it.
    made = subprocess.run(  # noqa: S603
        ["pg_dump", "--format=custom", "--schema-only", "--file", str(dump), dsn],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
        env=subprocess_env(password),
    )
    assert made.returncode == 0, f"pg_dump failed: {made.stderr[-300:]}"
    assert dump.is_file()

    (slot / "manifest.json").write_text(
        json.dumps(
            {
                "format": "kitchen-erp-backup/1",
                "created_at": "2026-12-27T03:30:00+00:00",
                "dump": {
                    "file": "db.dump",
                    "sha256": sha256_of(dump),
                    "bytes": dump.stat().st_size,
                },
                "receipts": [
                    {
                        "path": "slip.png",
                        "sha256": sha256_of(receipt),
                        "bytes": receipt.stat().st_size,
                    }
                ],
                "media": [
                    {
                        "path": "originals/tin.jpg",
                        "sha256": sha256_of(photo),
                        "bytes": photo.stat().st_size,
                    }
                ],
                "counts": {"purchase": 0},
            }
        )
    )
    return slot


def test_a_good_backup_verifies(tmp_path: Path):
    manifest = verify_backup(_good_backup(tmp_path))
    assert manifest["format"] == "kitchen-erp-backup/1"


def test_a_missing_manifest_is_not_a_backup(tmp_path: Path):
    slot = tmp_path / "2026-12-27"
    slot.mkdir()
    with pytest.raises(VerifyFailed, match=r"no manifest\.json"):
        verify_backup(slot)


def test_a_manifest_that_will_not_parse_is_caught(tmp_path: Path):
    slot = _good_backup(tmp_path)
    (slot / "manifest.json").write_text("{truncated")
    with pytest.raises(VerifyFailed, match="does not parse"):
        verify_backup(slot)


def test_a_changed_receipt_is_caught(tmp_path: Path):
    slot = _good_backup(tmp_path)
    (slot / "receipts" / "slip.png").write_bytes(b"\x89PNG something-else")
    with pytest.raises(VerifyFailed, match=r"slip\.png does not match its hash"):
        verify_backup(slot)


def test_a_missing_photo_is_caught(tmp_path: Path):
    slot = _good_backup(tmp_path)
    (slot / "media" / "originals" / "tin.jpg").unlink()
    with pytest.raises(VerifyFailed, match="is missing from the backup"):
        verify_backup(slot)


def test_a_dump_of_the_wrong_size_is_caught(tmp_path: Path):
    slot = _good_backup(tmp_path)
    with (slot / "db.dump").open("ab") as fh:
        fh.write(b"extra")
    with pytest.raises(VerifyFailed, match="bytes, the manifest says"):
        verify_backup(slot)


def test_a_truncated_dump_is_caught_even_when_the_manifest_agrees(tmp_path: Path):
    """The case a hash alone cannot see.

    Hash and size are taken from the file, so a dump truncated *before* the
    manifest was written agrees with itself perfectly. `pg_restore --list` is
    what notices that the archive cannot be read.
    """
    slot = _good_backup(tmp_path)
    dump = slot / "db.dump"
    dump.write_bytes(dump.read_bytes()[: max(len(dump.read_bytes()) // 3, 16)])
    manifest = json.loads((slot / "manifest.json").read_text())
    manifest["dump"]["sha256"] = sha256_of(dump)
    manifest["dump"]["bytes"] = dump.stat().st_size
    (slot / "manifest.json").write_text(json.dumps(manifest))

    with pytest.raises(VerifyFailed, match="cannot read the archive"):
        verify_backup(slot)


def test_verifying_writes_nothing_under_the_deployments_own_paths(tmp_path: Path, monkeypatch):
    """A verify must never copy files back: the internal disk has no room.

    Pointed at directories that would be written to if it did, and checked to be
    still empty afterwards.
    """
    from app.core.config import get_settings

    receipts = tmp_path / "live-receipts"
    media = tmp_path / "live-media"
    receipts.mkdir()
    media.mkdir()
    monkeypatch.setattr(get_settings(), "receipts_path", str(receipts))
    monkeypatch.setattr(get_settings(), "media_path", str(media))

    verify_backup(_good_backup(tmp_path))

    assert list(receipts.iterdir()) == []
    assert list(media.iterdir()) == []
