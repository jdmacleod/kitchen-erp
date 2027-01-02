"""The size a person chose on a maker's page that lists several (04, 2M; #683).

``product_proposal.chosen_size`` is the size's key on the captured page, or "other" when
the person buys none of those listed. Null while nobody has said.

Downgrade drops the column.

Revision ID: 0084
Revises: 0083
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("product_proposal", sa.Column("chosen_size", sa.Text()))


def downgrade() -> None:
    op.drop_column("product_proposal", "chosen_size")
