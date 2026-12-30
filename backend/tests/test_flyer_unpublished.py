"""A circular not published yet (18, U8a; #592): no Home row until three weeks have
passed, asked for daily, no try used. Every store is invented."""

from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.services import flyer_inbox, flyer_sources, flyers
from tests.conftest import run_alembic
from tests.test_flyers import WEDNESDAY, queue, report, requests, store  # noqa: F401
from tests.test_products_helper import helper  # noqa: F401  the stub helper's client


async def rows(now: datetime) -> list:
    async with get_sessionmaker()() as db:
        return await flyer_inbox.sources(db, now)


async def answer(helper_client, now: datetime, status: str) -> None:
    assert await queue(now) == 1
    [request] = await requests(helper_client)
    why = {"reason": "The page has moved."} if status == "failed" else {}
    r = await report(helper_client, request["id"], status=status, **why)
    assert r.status_code == 200, r.text


def household_midnight(days: int) -> datetime:
    """Midnight in the household's timezone, days after the first ad week's start."""
    zone = ZoneInfo(get_settings().household_timezone)
    return datetime.combine(flyers.today(WEDNESDAY) + timedelta(days=days), time(), zone)


async def test_a_week_not_up_yet_is_asked_for_daily_without_a_row(store, helper, owner_conn):  # noqa: F811
    for day in range(5):  # past the three tries a failing week gets
        now = WEDNESDAY + timedelta(days=day)
        await answer(helper, now, "unpublished")
        assert await queue(now + timedelta(hours=2)) == 0
        assert await rows(now) == []
    source = await owner_conn.fetchrow("SELECT failures, paused_until FROM ad_source")
    assert (source["failures"], source["paused_until"]) == (0, None)
    await answer(helper, WEDNESDAY + timedelta(days=5), "empty")
    assert await queue(WEDNESDAY + timedelta(days=6)) == 0  # read: the week is settled


async def test_days_not_up_yet_use_none_of_a_failing_weeks_tries(store, helper, owner_conn):  # noqa: F811
    statuses = ["unpublished", "failed", "unpublished", "failed", "failed"]
    for day, status in enumerate(statuses):
        now = WEDNESDAY + timedelta(days=day)
        assert await rows(now) == []
        await answer(helper, now, status)
    [row] = await rows(WEDNESDAY + timedelta(days=5))
    assert row.title.endswith("this week's circular wasn't read")
    assert "The page has moved. If the store moved it, change the store ids" in row.detail
    assert await queue(WEDNESDAY + timedelta(days=5)) == 0
    assert await owner_conn.fetchval("SELECT failures FROM ad_source") == 1


async def test_a_replay_that_finds_it_unpublished_gives_the_try_back(store, helper, owner_conn):  # noqa: F811
    assert await queue(WEDNESDAY) == 1
    [request] = await requests(helper)
    await report(helper, request["id"], status="failed", reason="Not where it was.")
    await report(helper, request["id"], status="unpublished")  # a newer adapter's reading
    for day in (1, 2, 3):  # three more tries, and only the third ends the week
        assert await owner_conn.fetchval("SELECT failures FROM ad_source") == 0
        await answer(helper, WEDNESDAY + timedelta(days=day), "failed")
    assert await owner_conn.fetchval("SELECT failures FROM ad_source") == 1
    assert await queue(WEDNESDAY + timedelta(days=4)) == 0


async def test_check_now_finding_it_unpublished_clears_the_failed_weeks_row(store, helper):  # noqa: F811
    for day in range(flyers.ATTEMPTS_PER_WEEK):
        await answer(helper, WEDNESDAY + timedelta(days=day), "failed")
    now = WEDNESDAY + timedelta(days=3)
    assert len(await rows(now)) == 1
    async with get_sessionmaker()() as db:
        await flyer_sources.check_now(db, uuid.UUID(store["id"]), now)
    [request] = await requests(helper)
    await report(helper, request["id"], status="unpublished")
    assert await rows(now) == []


async def test_three_weeks_after_the_last_read_the_row_comes_back(store, helper):  # noqa: F811
    await answer(helper, WEDNESDAY, "empty")
    for week in (1, 2):
        await answer(helper, WEDNESDAY + timedelta(days=7 * week), "unpublished")
    midnight = household_midnight(flyer_inbox.QUIET_DAYS)
    assert await rows(midnight - timedelta(minutes=1)) == []
    [row] = await rows(midnight)
    assert row.title.endswith("no new circular for three weeks")
    assert row.detail.startswith("The store may have moved it.")
    assert row.created_at == midnight
    # The next week's request, still unanswered, doesn't hide it; a read does.
    third = WEDNESDAY + timedelta(days=21)
    assert await queue(third) == 1
    assert len(await rows(third)) == 1
    [request] = await requests(helper)
    await report(helper, request["id"], status="empty")
    assert await rows(third) == []


async def test_a_source_never_read_counts_from_the_first_week_asked_for(store, helper):  # noqa: F811
    for week in range(3):
        await answer(helper, WEDNESDAY + timedelta(days=7 * week), "unpublished")
    midnight = household_midnight(flyer_inbox.QUIET_DAYS)
    assert await rows(midnight - timedelta(minutes=1)) == []
    assert len(await rows(midnight)) == 1


async def test_migration_0074_turns_unpublished_runs_into_failed_ones_going_down(
    store,  # noqa: F811
    helper,  # noqa: F811
    owner_conn,
):
    await answer(helper, WEDNESDAY, "unpublished")
    run_alembic("downgrade", "0073")
    await dispose_engine()
    try:
        run = await owner_conn.fetchrow("SELECT status, reason FROM flyer_run")
        assert (run["status"], run["reason"]) == (
            "failed",
            "This week's circular wasn't published yet.",
        )
        # The table is append-only again.
        assert await owner_conn.fetchval(
            "SELECT tgenabled = 'O' FROM pg_trigger WHERE tgname = 'trg_flyer_run_append_only'"
        )
    finally:
        run_alembic("upgrade", "head")
        await dispose_engine()
