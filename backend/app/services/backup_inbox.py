"""The inbox's "Backups" row: what a person must do before backups work again.

It is a row because nothing the system can do on its own fixes it, which is the
rule for what belongs in the inbox. The state and its reason are the ``backup``
health check's, so the row and Settings never disagree. What to do depends on how
the latest run failed (``backup_run.code``), and is one sentence rather than a
pointer to ``docs/operations.md``, which has the longer version for each code.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.inbox import InboxItem
from app.services.health import BACKUP_REASONS, check_backup

ADVICE = {
    "target_missing": "Plug in the backup drive, then run make up on the host.",
    "insufficient_space": (
        "Free space on it, or lower BACKUP_KEEP or BACKUP_KEEP_MONTHLY in .env and run make up. "
        "Then run make backup-now on the host."
    ),
    "dump_failed": "Run make backup-now on the host. If it fails again, it says why.",
    "verify_failed": (
        "Run make backup-now on the host. If it fails again, it says whether files "
        "are missing or the drive may be failing."
    ),
    "unexpected": "Run make backup-now on the host. If it fails again, it says why.",
}
# The last run did not fail, yet there is no recent backup: nothing is running
# them. The service cannot start while its drive is away, so that comes first.
NOT_RUNNING = "Check that the backup drive is plugged in, then run make up on the host."


def wording(reason: str, code: str | None) -> str:
    """The row's text: the check's reason, how the last run failed when the reason
    does not say, and what to do about it."""
    cause = BACKUP_REASONS.get(code or "")
    said = reason if cause is None or cause == reason else f"{reason}: {cause}"
    return f"{said[:1].upper()}{said[1:]}. {ADVICE.get(code or '', NOT_RUNNING)}"


async def backups(db: AsyncSession) -> list[InboxItem]:
    """One row while the check is amber. A deployment with no backup drive on
    purpose reads "not set up", which is ok, and is not waiting on anybody."""
    check = await check_backup(db)
    detail = check.detail or {}
    if check.status == "ok" or "reason" not in detail:
        return []
    last = detail.get("last_run") or {}
    return [
        InboxItem(
            kind="backups",
            title="Backups need you",
            detail=wording(detail["reason"], last.get("code")),
            action_label="Open system",
            action_route="/settings/system",
            # The row is about the state now, not a past event: it clears when a
            # backup succeeds.
            created_at=datetime.now(UTC),
        )
    ]
