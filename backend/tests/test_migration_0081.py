"""Migration 0081 lets a job stand at the file stage, and back (22, 2Z)."""

from __future__ import annotations

import asyncpg

from tests.conftest import run_alembic

_CHECK = "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'ck_ingest_job_stage'"


async def test_round_trip_sends_a_waiting_job_back_to_resolve(
    owner_conn: asyncpg.Connection, admin
):
    assert "'file'" in await owner_conn.fetchval(_CHECK)
    await owner_conn.execute(
        "WITH d AS (INSERT INTO receipt_document (id, sha256, image_path, mime, bytes, uploaded_by)"
        " VALUES (gen_random_uuid(), 'invented', 'x.png', 'image/png', 1, $1) RETURNING id)"
        " INSERT INTO ingest_job (id, receipt_document_id, stage, status, attempts)"
        " SELECT gen_random_uuid(), id, 'file', 'pending', 0 FROM d",
        admin.id,
    )
    run_alembic("downgrade", "0080")
    try:
        assert "'file'" not in await owner_conn.fetchval(_CHECK)
        assert await owner_conn.fetchval("SELECT stage FROM ingest_job") == "resolve"
    finally:
        run_alembic("upgrade", "head")
        # Pooled connections hold statements prepared against the old constraint.
        from app.core.db import dispose_engine

        await dispose_engine()
    assert "'file'" in await owner_conn.fetchval(_CHECK)
