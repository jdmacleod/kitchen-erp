"""The Consumer Price Index beside the price changes (20, 2Y-2; #582).

``cpi_value`` holds the published months of each series. ``cpi_fetch`` is one row saying
when BLS was last asked, so a failure or a restart doesn't ask again the same day.

Revision ID: 0076
Revises: 0075
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cpi_value",
        sa.Column("series_id", sa.Text(), primary_key=True),
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("value", sa.Numeric(10, 3), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("value > 0", name="ck_cpi_value_positive"),
    )
    op.create_table(
        "cpi_fetch",
        sa.Column("id", sa.SmallInteger(), primary_key=True, autoincrement=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_cpi_fetch_one_row"),
    )


def downgrade() -> None:
    op.drop_table("cpi_fetch")
    op.drop_table("cpi_value")
