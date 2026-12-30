"""A circular run can say the week isn't published yet (18, 2U-3; #592).

``flyer_run.status`` gains ``unpublished``: the helper reached the source and the new
week wasn't up. It is no failure, so it takes none of the week's tries, builds no pause
and needs no reason. Downgrade turns such runs into ``failed``, which an older version
understands; the table is append-only, so its trigger is off for that one update.

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-30
"""

from __future__ import annotations

from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None

_OLD = "status IN ('ok', 'empty', 'failed', 'not_allowed')"
_NEW = "status IN ('ok', 'empty', 'failed', 'not_allowed', 'unpublished')"

_OLD_REASON = "status IN ('ok', 'empty') OR reason IS NOT NULL"
_NEW_REASON = "status IN ('ok', 'empty', 'unpublished') OR reason IS NOT NULL"


def upgrade() -> None:
    op.drop_constraint("ck_flyer_run_status", "flyer_run", type_="check")
    op.create_check_constraint("ck_flyer_run_status", "flyer_run", _NEW)
    op.drop_constraint("ck_flyer_run_reason", "flyer_run", type_="check")
    op.create_check_constraint("ck_flyer_run_reason", "flyer_run", _NEW_REASON)


def downgrade() -> None:
    op.drop_constraint("ck_flyer_run_status", "flyer_run", type_="check")
    op.execute("ALTER TABLE flyer_run DISABLE TRIGGER trg_flyer_run_append_only")
    op.execute(
        "UPDATE flyer_run SET status = 'failed', "
        "reason = coalesce(reason, 'This week''s circular wasn''t published yet.') "
        "WHERE status = 'unpublished'"
    )
    op.execute("ALTER TABLE flyer_run ENABLE TRIGGER trg_flyer_run_append_only")
    op.create_check_constraint("ck_flyer_run_status", "flyer_run", _OLD)
    op.drop_constraint("ck_flyer_run_reason", "flyer_run", type_="check")
    op.create_check_constraint("ck_flyer_run_reason", "flyer_run", _OLD_REASON)
