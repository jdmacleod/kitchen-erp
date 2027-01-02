"""Rebuilds indexes after the C library under the database changed how it sorts text.

An index on text is stored in sorted order. A new database image can bring a C library
that sorts differently, and then a lookup can miss a row that is there and a unique
index can take a duplicate. PostgreSQL only warns. It remembers the version each
database was made with, so the change can be seen, and every index built again.
"""

from __future__ import annotations

from collections.abc import Callable

import asyncpg

_CHANGED = """
SELECT datcollversion AS made_with, pg_database_collation_actual_version(oid) AS now
FROM pg_database
WHERE datname = $1
  AND datcollversion IS DISTINCT FROM pg_database_collation_actual_version(oid)
"""

# CREATE DATABASE copies template1, and refuses while its version is the old one.
_SERVER_DATABASES = ("template1", "postgres")


async def rebuild_if_changed(dsn: str, say: Callable[[str], None]) -> bool:
    """Whether the database at ``dsn`` (the owner's) needed it. Cheap when it did not."""
    conn = await asyncpg.connect(dsn)
    try:
        name = await conn.fetchval("SELECT current_database()")
        is_superuser = await conn.fetchval(
            "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
        )
        rebuilt = await _rebuild(conn, name, say)
    finally:
        await conn.close()
    if is_superuser:
        for other in _SERVER_DATABASES:
            conn = await asyncpg.connect(dsn, database=other)
            try:
                await _rebuild(conn, other, say)
            finally:
                await conn.close()
    return rebuilt


async def _rebuild(conn: asyncpg.Connection, name: str, say: Callable[[str], None]) -> bool:
    changed = await conn.fetchrow(_CHANGED, name)
    if changed is None:
        return False
    say(
        f"Text sorts differently since the database image changed ({changed['made_with']} to "
        f"{changed['now']}). Rebuilding the indexes of {name}…"
    )
    quoted = '"' + name.replace('"', '""') + '"'
    # In this order: if it stops halfway, the next run sees the old version and starts again.
    await conn.execute(f"REINDEX DATABASE {quoted}")
    await conn.execute(f"ALTER DATABASE {quoted} REFRESH COLLATION VERSION")
    return True
