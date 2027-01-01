"""Clear the answers kept for retries (#635).

Until now a new API token's plaintext was kept in ``idempotency_key``, beside a
fast hash of each new user's request, password included, and nothing deleted
either. Neither is kept any more; this removes the ones already there. All rows
go, because a hash does not say what it was made from. They only serve a request
sent again within a day.

Downgrade changes nothing: what was deleted is not wanted back.

Revision ID: 0079
Revises: 0078
Create Date: 2027-01-01
"""

from __future__ import annotations

from alembic import op

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM idempotency_key")


def downgrade() -> None:
    pass
