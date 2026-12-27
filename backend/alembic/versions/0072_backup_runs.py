"""Backup runs (the 2026-12 review's Part 1, 1.2): what each nightly run and drill did.

``backup_run`` is one row per finished run of the nightly loop or the restore
drill. A manual ``kerp backup`` writes none, so the ``backup`` health check
reads only runs that were scheduled. The table is append-only like the other
facts (non-negotiable 4): the runtime role loses UPDATE and DELETE, and
``kerp_reject_modification`` is the second line of defence.

``code`` names the outcome (``ok``, ``target_missing``, ``insufficient_space``,
``dump_failed``, ``verify_failed``, ``drill_failed``, ``unexpected``), so the
check's rules and the inbox row key on a value rather than on message text; each
code is anchored in ``docs/operations.md``. A check constraint keeps ``status``
and ``code`` in step, so a row cannot claim success with a failure code.

``path`` holds the slot directory's name only (``2026-12-27``), never a path on
the host: the backup drive's real name stays out of the database (SECURITY.md).

Downgrade drops the trigger and the table. The rows are a record of past runs,
not a derivation, so nothing rebuilds them; the check reports "no backup yet"
until the next run, which is the truth after a downgrade.

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

APP_ROLE = "kerp_app"

KINDS = "'backup', 'drill'"
STATUSES = "'ok', 'failed'"
CODES = (
    "'ok', 'target_missing', 'insufficient_space', 'dump_failed', "
    "'verify_failed', 'drill_failed', 'unexpected'"
)


def upgrade() -> None:
    op.create_table(
        "backup_run",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("path", sa.String(32)),
        sa.Column("counts", JSONB),
        sa.Column("bytes", sa.BigInteger),
        sa.Column("error", sa.Text),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(f"kind IN ({KINDS})", name="ck_backup_run_kind"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_backup_run_status"),
        sa.CheckConstraint(f"code IN ({CODES})", name="ck_backup_run_code"),
        sa.CheckConstraint(
            "(status = 'ok') = (code = 'ok')", name="ck_backup_run_status_code_agree"
        ),
    )
    # The check reads the newest run of a kind.
    op.create_index("ix_backup_run_kind_finished", "backup_run", ["kind", "finished_at"])

    # A fact: insert and read only (non-negotiable 4).
    op.execute(f"REVOKE UPDATE, DELETE ON backup_run FROM {APP_ROLE}")
    op.execute(
        "CREATE TRIGGER trg_backup_run_append_only BEFORE UPDATE OR DELETE "
        "ON backup_run FOR EACH ROW EXECUTE FUNCTION kerp_reject_modification()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_backup_run_append_only ON backup_run")
    op.drop_index("ix_backup_run_kind_finished", table_name="backup_run")
    op.drop_table("backup_run")
