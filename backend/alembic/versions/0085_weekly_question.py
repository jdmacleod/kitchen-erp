"""The weekly review's questions (22, UI-11; #688).

One row per question chosen for a week, so that a week's questions stay the same, Skip
lasts until the next week, and a question unanswered for eight weeks can fade.

Downgrade drops it. No answer is lost: answers are kept by each question's own page.

Revision ID: 0085
Revises: 0084
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weekly_question",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("asked_on", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("skipped_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        *(
            sa.Column(n, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
            for n in ("created_at", "updated_at")
        ),
        sa.UniqueConstraint("week", "kind", "subject", name="uq_weekly_question_subject"),
        sa.CheckConstraint(
            "kind IN ('identify', 'proposal', 'pack', 'recipe_name')",
            name="ck_weekly_question_kind",
        ),
    )


def downgrade() -> None:
    op.drop_table("weekly_question")
