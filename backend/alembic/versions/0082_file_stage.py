"""The file stage (22, 2Z): a job may stand at ``file``, between resolve and review.

The stage records what the bar for filing would have decided; it files nothing.

Downgrade sends a job waiting there back to ``resolve``, which leads to review. The
stored results stay: they are append-only, and nothing older reads them.

Revision ID: 0082
Revises: 0081
Create Date: 2027-01-02
"""

from __future__ import annotations

from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None

_BEFORE = ("captured", "ocr", "header", "lines", "resolve", "review", "committed")
_AFTER = ("captured", "ocr", "header", "lines", "resolve", "file", "review", "committed")


def _allow(stages: tuple[str, ...]) -> None:
    op.drop_constraint("ck_ingest_job_stage", "ingest_job", type_="check")
    op.create_check_constraint(
        "ck_ingest_job_stage", "ingest_job", f"stage IN ({', '.join(repr(s) for s in stages)})"
    )


def upgrade() -> None:
    _allow(_AFTER)


def downgrade() -> None:
    op.execute("UPDATE ingest_job SET stage = 'resolve' WHERE stage = 'file'")
    _allow(_BEFORE)
