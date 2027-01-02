"""Backup runs: what the nightly loop and the restore drill did, as facts.

``backup_run`` is append-only (the plan's 1.2). One row is written when a run
ends, by the nightly loop or the drill and by nothing else: a manual
``kerp backup`` writes none, so the ``backup`` health check reads only the runs
that were scheduled. ``code`` names the outcome so the check's rules and the
inbox row key on a value rather than on message text; each code is anchored in
``docs/operations.md``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKey

KINDS = ("backup", "drill")
STATUSES = ("ok", "failed")
# Every way a run can end. `ok` is the only non-failure.
CODES = (
    "ok",
    "target_missing",
    "insufficient_space",
    "dump_failed",
    "verify_failed",
    "drill_failed",
    "unexpected",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class BackupRun(UUIDPrimaryKey, Base):
    """Append-only: one finished backup or drill."""

    __tablename__ = "backup_run"
    __table_args__ = (
        CheckConstraint(_in("kind", KINDS), name="ck_backup_run_kind"),
        CheckConstraint(_in("status", STATUSES), name="ck_backup_run_status"),
        CheckConstraint(_in("code", CODES), name="ck_backup_run_code"),
        # An ok run always carries code 'ok', and a failed run never does.
        CheckConstraint(
            "(status = 'ok') = (code = 'ok')",
            name="ck_backup_run_status_code_agree",
        ),
        # The health check reads the newest run of a kind.
        Index("ix_backup_run_kind_finished", "kind", "finished_at", postgresql_using="btree"),
    )

    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    # The slot directory's name only ("2026-12-27"), never a path on the host:
    # the backup drive's real name is not written into the database.
    path: Mapped[str | None] = mapped_column(String(32))
    # Table counts as the manifest recorded them, and the files copied. On a good
    # backup also `held`: how many backups the drive has, and the oldest's night.
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    # The failure in one line, with any URL credentials redacted (CAP4).
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
