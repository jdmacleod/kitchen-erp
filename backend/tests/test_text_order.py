"""Indexes are rebuilt once after the database's C library changes (issue 640)."""

from __future__ import annotations

import os

import asyncpg

from app.services.text_order import rebuild_if_changed

OWNER_DSN = os.environ["MIGRATION_DATABASE_URL"].replace("+asyncpg", "")


async def _index_file(conn: asyncpg.Connection) -> int:
    """Changes when the index is written anew."""
    return await conn.fetchval("SELECT pg_relation_filenode('vendor_pkey'::regclass)")


async def test_rebuilds_once_when_the_version_differs():
    conn = await asyncpg.connect(OWNER_DSN)
    try:
        name = await conn.fetchval("SELECT current_database()")
        said: list[str] = []
        assert not await rebuild_if_changed(OWNER_DSN, said.append)
        before = await _index_file(conn)
        assert said == []

        await conn.execute(
            "UPDATE pg_database SET datcollversion = '2.31' WHERE datname = $1", name
        )
        assert await rebuild_if_changed(OWNER_DSN, said.append)
        after = await _index_file(conn)
        assert after != before
        assert len(said) == 1
        assert name in said[0]

        assert not await rebuild_if_changed(OWNER_DSN, said.append)
        assert await _index_file(conn) == after
    finally:
        await conn.close()


async def test_template1_is_refreshed_so_databases_can_be_made():
    conn = await asyncpg.connect(OWNER_DSN)
    version = "SELECT datcollversion FROM pg_database WHERE datname = 'template1'"
    change = "UPDATE pg_database SET datcollversion = $1 WHERE datname = 'template1'"
    now = await conn.fetchval(version)
    try:
        await conn.execute(change, "2.31")
        await rebuild_if_changed(OWNER_DSN, lambda _: None)
        assert await conn.fetchval(version) == now
    finally:
        # The server is shared: a wrong version here stops every later test run.
        await conn.execute(change, now)
        await conn.close()
