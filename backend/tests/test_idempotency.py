"""Retries with an Idempotency-Key, and what is never kept for one (#635)."""

import asyncio
import signal
import uuid
from collections.abc import Callable

import asyncpg
import httpx
import pytest

from app import worker
from app.core.db import dispose_engine, get_sessionmaker
from tests import geo_helpers as gh
from tests.conftest import MEMBER, run_alembic

clean_geo = gh.clean_geo
__all__ = ["clean_geo"]

VENDOR = {"name": "Larkspur Market", "kind": "independent"}


async def test_same_key_same_body_replays(admin_client: httpx.AsyncClient):
    headers = {"Idempotency-Key": "abc-123"}
    first = await admin_client.post("/api/v1/vendors", json=VENDOR, headers=headers)
    second = await admin_client.post("/api/v1/vendors", json=VENDOR, headers=headers)
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert second.headers.get("Idempotent-Replayed") == "true"
    listed = await admin_client.get("/api/v1/vendors")
    assert len(listed.json()["items"]) == 1


async def test_same_key_different_body_is_422(admin_client: httpx.AsyncClient):
    headers = {"Idempotency-Key": "abc-456"}
    first = await admin_client.post("/api/v1/vendors", json=VENDOR, headers=headers)
    assert first.status_code == 201
    second = await admin_client.post(
        "/api/v1/vendors", json={**VENDOR, "name": "Gullwing Grocer"}, headers=headers
    )
    assert second.status_code == 422
    assert second.json()["error"]["code"] == "idempotency_key_reused"


async def test_no_key_keeps_nothing(
    admin_client: httpx.AsyncClient, owner_conn: asyncpg.Connection
):
    r = await admin_client.post("/api/v1/vendors", json=VENDOR)
    assert r.status_code == 201
    assert await owner_conn.fetchval("SELECT count(*) FROM idempotency_key") == 0


async def test_a_new_tokens_plaintext_is_never_stored(
    admin_client: httpx.AsyncClient, owner_conn: asyncpg.Connection
):
    headers = {"Idempotency-Key": "token-1"}
    made = [
        await admin_client.post("/api/v1/api-tokens", json={"name": "phone"}, headers=headers)
        for _ in range(2)
    ]
    assert [r.status_code for r in made] == [201, 201]
    assert made[0].headers["Cache-Control"] == "no-store"
    assert made[0].json()["plaintext"] != made[1].json()["plaintext"]
    assert await owner_conn.fetchval("SELECT count(*) FROM idempotency_key") == 0
    stored = await owner_conn.fetch("SELECT t::text AS row FROM api_token t")
    assert len(stored) == 2
    assert not any(r.json()["plaintext"] in row["row"] for r in made for row in stored)


async def test_a_new_users_password_leaves_no_fast_hash(
    admin_client: httpx.AsyncClient, owner_conn: asyncpg.Connection
):
    headers = {"Idempotency-Key": "user-1"}
    first = await admin_client.post("/api/v1/users", json={**MEMBER}, headers=headers)
    again = await admin_client.post("/api/v1/users", json={**MEMBER}, headers=headers)
    assert (first.status_code, again.status_code) == (201, 409)
    assert await owner_conn.fetchval("SELECT count(*) FROM idempotency_key") == 0


async def _keep(conn: asyncpg.Connection, key: str, hours: int) -> None:
    await conn.execute(
        "INSERT INTO idempotency_key"
        " (id, user_id, key, request_hash, status_code, response_body, created_at)"
        " SELECT $1, id, $2, 'x', 201, '{}', now() - make_interval(hours => $3)"
        " FROM app_user LIMIT 1",
        uuid.uuid4(),
        key,
        hours,
    )


async def test_the_worker_sweeps_answers_past_a_day(admin, owner_conn: asyncpg.Connection):
    await _keep(owner_conn, "old", 25)
    await _keep(owner_conn, "new", 23)
    await worker._sweep_answers(get_sessionmaker())
    kept = await owner_conn.fetch("SELECT key FROM idempotency_key")
    assert [row["key"] for row in kept] == ["new"]


async def test_a_busy_worker_still_sweeps(monkeypatch: pytest.MonkeyPatch):
    """Every poll finds a job, so the worker is never idle; time passes an hour at once."""
    loop = asyncio.get_running_loop()
    now, sweeps, jobs = loop.time(), [], []

    async def sweep(_: object) -> None:
        sweeps.append(len(jobs))

    async def busy(*_: object, **__: object) -> bool:
        jobs.append(1)
        if len(jobs) == 3:
            monkeypatch.setattr(loop, "time", lambda: now + 2 * worker.SWEEP_SECONDS)
        if len(jobs) == 5:
            handlers[signal.SIGTERM]()
        return True

    handlers: dict[int, Callable[[], None]] = {}
    monkeypatch.setattr(loop, "add_signal_handler", handlers.__setitem__)
    monkeypatch.setattr(worker, "prepare", lambda: False)
    monkeypatch.setattr(worker, "_sweep_answers", sweep)
    monkeypatch.setattr(worker, "run_once", busy)
    await worker.run()
    assert sweeps == [0, 3]  # at the start, then once the hour was up, between jobs


async def test_migration_0079_clears_what_was_kept(admin, owner_conn: asyncpg.Connection):
    run_alembic("downgrade", "0078")
    await dispose_engine()
    try:
        await _keep(owner_conn, "before", 1)
    finally:
        run_alembic("upgrade", "head")
        await dispose_engine()
    assert await owner_conn.fetchval("SELECT count(*) FROM idempotency_key") == 0
