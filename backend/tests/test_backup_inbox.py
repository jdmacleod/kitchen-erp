"""The inbox's "Backups" row says what to do for the way the last run failed."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.core.config import get_settings
from app.models.backups import CODES
from app.services.backup_inbox import ADVICE
from app.services.health import BACKUP_REASONS
from tests import ingest_helpers as ih
from tests.pricebook_helpers import make_location
from tests.resolution_helpers import make_receipt_purchase

receipts_dir = ih.receipts_dir


async def _run(owner_conn, *, code: str, ago: timedelta, kind: str = "backup") -> None:
    await owner_conn.execute(
        "INSERT INTO backup_run (id, kind, started_at, finished_at, status, code) "
        "VALUES (gen_random_uuid(), $1, $2, $2, $3, $4)",
        kind,
        datetime.now(UTC) - ago,
        "ok" if code == "ok" else "failed",
        code,
    )


async def _rows(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get("/api/v1/inbox")
    assert r.status_code == 200, r.text
    return [i for i in r.json()["items"] if i["kind"] == "backups"]


def test_every_failure_of_a_backup_has_its_own_reason_and_advice():
    failures = set(CODES) - {"ok", "drill_failed"}
    assert set(ADVICE) == failures
    assert failures <= set(BACKUP_REASONS)


async def test_no_row_when_backups_are_off_or_recent(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch
):
    assert await _rows(admin_client) == []
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    await _run(owner_conn, code="ok", ago=timedelta(hours=5))
    assert await _rows(admin_client) == []


@pytest.mark.parametrize(
    ("code", "said"),
    [
        (
            "insufficient_space",
            "Not enough space on the backup drive. Free space on it, or lower BACKUP_KEEP",
        ),
        ("dump_failed", "The database dump failed. Run make backup-now on the host."),
        ("verify_failed", "The backup did not verify. Run make backup-now on the host."),
        ("unexpected", "The backup run stopped unexpectedly. Run make backup-now on the host."),
    ],
)
async def test_the_row_says_what_to_do_for_the_failure(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch, code: str, said: str
):
    """A full drive or a failed dump is not fixed by plugging the drive in."""
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    await _run(owner_conn, code="ok", ago=timedelta(hours=26))
    await _run(owner_conn, code=code, ago=timedelta(hours=2))
    [row] = await _rows(admin_client)
    assert row["detail"].startswith(said)
    assert "Plug in" not in row["detail"]
    assert row["action_route"] == "/settings/system"


async def test_a_drive_left_out_says_to_plug_it_in(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch
):
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    await _run(owner_conn, code="ok", ago=timedelta(days=9))
    await _run(owner_conn, code="target_missing", ago=timedelta(days=8))
    # A drill belongs to Settings, not to what the household is asked to do.
    await _run(owner_conn, code="ok", ago=timedelta(days=9), kind="drill")
    [row] = await _rows(admin_client)
    assert row["detail"] == (
        "No backup for 9 days: backup drive not mounted. "
        "Plug in the backup drive, then run make up on the host."
    )


async def test_backups_that_stopped_or_never_started(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch
):
    """No failure to go by: the service is not running."""
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    todo = "Check that the backup drive is plugged in, then run make up on the host."
    [row] = await _rows(admin_client)
    assert row["detail"] == f"No backup yet. {todo}"
    await _run(owner_conn, code="ok", ago=timedelta(days=3))
    [row] = await _rows(admin_client)
    assert row["detail"].startswith("Last backup 3 ")
    assert row["detail"].endswith(todo)


async def test_receipts_come_first_then_backups(
    admin_client: httpx.AsyncClient, owner_conn, monkeypatch, receipts_dir
):
    monkeypatch.setattr(get_settings(), "backup_enabled", True)
    location = await make_location(admin_client, "Tideline Market", "Harbor Street")
    user = await owner_conn.fetchval("SELECT id FROM app_user LIMIT 1")
    lines = [{"raw_text": "OAT BEV 1L", "line_total": "3.49"}]
    await make_receipt_purchase(user, location["id"], lines)
    items = (await admin_client.get("/api/v1/inbox")).json()["items"]
    assert [item["kind"] for item in items[:2]] == ["receipt", "backups"]
