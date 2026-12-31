"""The CPI beside the price changes (20, 2Y-2). Index values, products and stores are invented."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import asyncpg
import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from typer.testing import CliRunner

from app.catalog import cpi as calc
from app.catalog import cpi_areas, price_changes
from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.models import CpiFetch, CpiValue
from app.services import cpi
from tests.conftest import run_alembic
from tests.pricebook_helpers import make_location, make_product

US, LOCAL = "CUUR0000SAF11", "CUURS49ASAF11"
YEARS = range(2023, 2027)


def month(year: int, number: int) -> date:
    return date(year, number, 1)


def _bought(name: int, price: str, qty: str, unit: str, at: datetime) -> price_changes.Bought:
    return price_changes.Bought(
        product_id=uuid.UUID(int=name),
        purchase_id=uuid.uuid4(),
        observation_id=uuid.uuid4(),
        purchased_at=at,
        price=Decimal(price),
        qty=Decimal(qty),
        unit=unit,
        store=uuid.UUID(int=9),
    )


def _on(year: int, number: int) -> datetime:
    return datetime(year, number, 15, 18, tzinfo=UTC)


def _repeats(*rows: price_changes.Bought) -> list[price_changes.Repeat]:
    return price_changes.repeats(list(rows), date(2025, 12, 31), date(2026, 12, 30), UTC)


def _worked_example() -> list[price_changes.Repeat]:
    return _repeats(
        _bought(1, "4.00", "1", "each", _on(2026, 1)),
        _bought(1, "4.40", "1", "each", _on(2026, 9)),
        _bought(2, "1.50", "1", "lb", _on(2026, 5)),
        _bought(2, "3.75", "3", "lb", _on(2026, 9)),
        _bought(3, "3.50", "1", "each", _on(2026, 8)),
        _bought(3, "3.50", "1", "each", _on(2026, 9)),
    )


INDEX = {
    month(2026, 1): Decimal(300),
    month(2026, 5): Decimal(303),
    month(2026, 8): Decimal(306),
    month(2026, 9): Decimal(306),
}


def test_the_worked_example():  # Y16
    moved = calc.yardstick(_worked_example(), INDEX, UTC)
    assert moved is not None and moved.quantize(Decimal("0.01")) == Decimal("0.12")


def test_a_missing_month_borrows_from_up_to_three_months_before():  # Y20
    index = {month(2025, 9): Decimal(100), month(2026, 2): Decimal(110)}
    assert calc.value_for(index, month(2025, 12)) == 100
    assert calc.value_for(index, month(2026, 1)) is None
    assert calc.value_for(index, month(2025, 8)) is None  # never from a later month
    assert calc.yardstick(_worked_example(), index, UTC) is None
    # A price to check is in no total, so its months are not needed.
    odd = _repeats(
        _bought(1, "4.00", "1", "each", _on(2026, 1)),
        _bought(1, "40.00", "1", "each", _on(2026, 9)),
    )
    assert calc.yardstick(odd, index, UTC) == 0


def test_the_published_change_never_uses_another_month():  # Y21
    index = {month(2025, 9): Decimal(100), month(2026, 9): Decimal("103.1")}
    assert calc.published_change(index) == (month(2026, 9), Decimal("3.1"))
    index[month(2026, 10)] = Decimal(104)
    assert calc.published_change(index) == (month(2026, 10), None)


# --- the settings ---


def _settings(**values: object) -> Settings:
    return Settings(_env_file=None, database_url="x", migration_database_url="y", **values)


def test_an_unknown_area_stops_the_start_and_names_the_valid_ones():  # Y22
    assert _settings(cpi_area=" s49a ").cpi_area == "S49A"
    assert _settings(cpi_area="").cpi_area == ""
    for wrong in ("S99Z", cpi_areas.NATIONAL):
        with pytest.raises(ValidationError) as caught:
            _settings(cpi_area=wrong)
        for code in cpi_areas.NAMES.keys() - {cpi_areas.NATIONAL}:
            assert code in str(caught.value)


# --- the reply, which is untrusted ---


def _series(code: str, points: dict[tuple[str, str], object]) -> dict:
    data = [{"year": y, "period": p, "value": v, "footnotes": [{}]} for (y, p), v in points.items()]
    return {"seriesID": code, "data": data}


def _reply(*series: dict, status: str = "REQUEST_SUCCEEDED") -> bytes:
    return json.dumps({"status": status, "message": [], "Results": {"series": series}}).encode()


GOOD = _series(US, {("2026", "M11"): "323.570", ("2025", "M10"): "-", ("2025", "M11"): "313.8"})


def test_a_month_not_published_has_no_value():
    assert cpi.parse(_reply(GOOD), [US], YEARS) == {
        US: {month(2026, 11): Decimal("323.570"), month(2025, 11): Decimal("313.8")}
    }


@pytest.mark.parametrize(
    "raw",
    [
        b"<html>Access Denied</html>",
        b"[" * 100_000,
        _reply(GOOD, status="REQUEST_NOT_PROCESSED"),
        _reply(),
        _reply(GOOD, GOOD),
        _reply(GOOD, _series(LOCAL, {("2026", "M11"): "300"})),
        _reply(_series(LOCAL, {("2026", "M11"): "300"})),
        _reply(_series(US, {("2026", "M11"): "-"})),
        *(
            _reply(_series(US, {("2026", "M10"): "300", point: value}))
            for point, value in (
                (("2026", "M11"), "n/a"),
                (("2026", "M11"), "NaN"),
                (("2026", "M11"), "1e3"),
                (("2026", "M11"), "-3"),
                (("2026", "M11"), "0"),
                (("2026", "M11"), 323.57),
                (("2026", "M11"), "9999999"),
                (("2026", "M13"), "300"),
                (("2026", "S01"), "300"),
                (("2019", "M11"), "300"),
                (("0000", "M11"), "300"),
            )
        ),
    ],
)
def test_anything_unexpected_refuses_the_whole_reply(raw: bytes):  # Y18
    with pytest.raises(cpi.CpiError):
        cpi.parse(raw, [US], YEARS)


# --- asking and storing ---


class Bls:
    """A stand-in for the BLS API that remembers what it was asked."""

    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []
        self.base = Decimal(300)
        self.answer: httpx.Response | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.answer is not None:
            return self.answer
        codes = json.loads(request.content)["seriesid"]
        points = {("2026", "M10"): str(self.base), ("2025", "M10"): str(self.base - 10)}
        return httpx.Response(200, content=_reply(*(_series(c, points) for c in codes)))


@pytest.fixture
def bls(monkeypatch) -> Bls:
    server = Bls()
    monkeypatch.setattr(cpi, "http_transport", httpx.MockTransport(server))
    monkeypatch.setattr(cpi, "_today", lambda: date(2026, 12, 30))
    monkeypatch.setattr(get_settings(), "enable_cpi", True)
    monkeypatch.setattr(get_settings(), "cpi_area", "S49A")
    return server


async def _stored() -> dict[tuple[str, date], Decimal]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(select(CpiValue.series_id, CpiValue.month, CpiValue.value))
        return {(r.series_id, r.month): r.value for r in rows}


async def test_the_request_holds_series_and_years_and_nothing_else(db_session, bls):  # Y17
    assert await cpi.fetch_if_due(db_session) == 4
    [request] = bls.asked
    assert str(request.url) == "https://api.bls.gov/publicAPI/v1/timeseries/data/"
    assert json.loads(request.content) == {
        "seriesid": [LOCAL, US],
        "startyear": "2023",
        "endyear": "2026",
    }
    assert "cookie" not in request.headers and "authorization" not in request.headers


async def test_one_request_a_day_also_after_a_failure(db_session, bls, owner_conn):  # Y17
    bls.answer = httpx.Response(503)
    with pytest.raises(cpi.CpiError, match="503"):
        await cpi.fetch_if_due(db_session)
    bls.answer = None
    async with get_sessionmaker()() as restarted:
        assert await cpi.fetch_if_due(restarted) is None
    assert len(bls.asked) == 1 and await _stored() == {}
    await owner_conn.execute("UPDATE cpi_fetch SET asked_at = now() - interval '25 hours'")
    assert await cpi.fetch_if_due(db_session) == 4
    assert await db_session.scalar(select(func.count()).select_from(CpiFetch)) == 1


async def test_asking_by_hand_keeps_to_the_same_limit(db_session, bls):  # Y17
    assert await cpi.fetch_if_due(db_session) == 4
    before = await _stored()
    with pytest.raises(cpi.CpiError, match="already asked in the last 24 hours"):
        await cpi.fetch(db_session)
    assert len(bls.asked) == 1 and await _stored() == before


async def test_nothing_is_asked_while_last_month_is_stored_or_it_is_off(
    db_session, bls, monkeypatch
):  # Y15
    monkeypatch.setattr(cpi, "_today", lambda: date(2026, 11, 30))
    assert await cpi.fetch_if_due(db_session) == 4
    assert await cpi._up_to_date(db_session, [LOCAL, US])
    assert not await cpi._up_to_date(db_session, ["CUURS12ASAF11", US])  # another area chosen
    monkeypatch.setattr(cpi, "_today", lambda: date(2026, 12, 1))
    assert not await cpi._up_to_date(db_session, [LOCAL, US])
    monkeypatch.setattr(get_settings(), "enable_cpi", False)
    assert await cpi.fetch_if_due(db_session) is None
    assert await cpi.stored(db_session) == []
    assert len(bls.asked) == 1


async def test_a_new_base_leaves_no_old_value(db_session, bls, owner_conn):  # Y19
    await owner_conn.execute(
        "INSERT INTO cpi_value VALUES ($1, '2024-01-01', 950, now()),"
        " ('OTHER', '2024-01-01', 1, now())",
        US,
    )
    bls.base = Decimal(120)
    await cpi.fetch(db_session)
    assert await _stored() == {
        ("OTHER", month(2024, 1)): Decimal(1),
        **{(s, month(2026, 10)): Decimal(120) for s in (US, LOCAL)},
        **{(s, month(2025, 10)): Decimal(110) for s in (US, LOCAL)},
    }


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(302, headers={"location": "https://example.com/"}),
        httpx.Response(200, content=b"{" + b" " * cpi.MAX_BYTES),
        httpx.Response(200, content=_reply(GOOD)),
    ],
    ids=["a redirect", "too large", "one series of two"],
)
async def test_a_refused_reply_changes_nothing_stored(db_session, bls, owner_conn, answer):  # Y18
    await cpi.fetch(db_session)
    before = await _stored()
    await owner_conn.execute("UPDATE cpi_fetch SET asked_at = now() - interval '25 hours'")
    bls.answer = answer
    with pytest.raises(cpi.CpiError):
        await cpi.fetch(db_session)
    assert await _stored() == before
    assert len(bls.asked) == 2  # the redirect was not followed


async def test_a_server_that_cannot_be_reached_is_an_error_in_words(db_session, bls, monkeypatch):
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    monkeypatch.setattr(cpi, "http_transport", httpx.MockTransport(refuse))
    with pytest.raises(cpi.CpiError, match="Couldn't reach BLS"):
        await cpi.fetch(db_session)


async def test_the_worker_carries_on_after_a_failure(bls, caplog):
    from app.worker import _fetch_cpi

    bls.answer = httpx.Response(500)
    await _fetch_cpi(get_sessionmaker())
    assert "cpi not fetched" in caplog.text


def test_the_command_says_when_it_is_off(monkeypatch):
    from app.cli import cli

    monkeypatch.setattr(get_settings(), "enable_cpi", False)
    result = CliRunner().invoke(cli, ["cpi", "fetch"])
    assert result.exit_code == 1 and "ENABLE_CPI=true" in result.output


# --- the page's figures ---


async def _buy_again(client, products: int) -> None:
    """Each product twice, at 4.00 and then 4.40."""
    loc = await make_location(client, "Lantern Market", "Lantern Market")
    made = [await make_product(client, f"grain {n}", f"Grain {n}") for n in range(products)]
    now = datetime.now(UTC)
    for days_ago, price in ((40, "4.00"), (2, "4.40")):
        body = {
            "vendor_location_id": loc["id"],
            "purchased_at": (now - timedelta(days=days_ago)).isoformat(),
            "lines": [
                {"product_id": p["id"], "line_total": price, "qty": "1", "unit": "each"}
                for p in made
            ],
        }
        r = await client.post("/api/v1/purchases", json=body)
        assert r.status_code == 201, r.text


async def _index(owner: asyncpg.Connection, series: str, months: int, step: str) -> date:
    """Values for the last ``months`` months, 300 and up by ``step`` a month; the newest."""
    newest = datetime.now(UTC).date().replace(day=1)
    for back in range(months):
        value = Decimal(300) + Decimal(step) * (months - back)
        await owner.execute(
            "INSERT INTO cpi_value VALUES ($1, $2, $3, now())",
            series,
            price_changes.months_before(newest, back),
            value,
        )
    return newest


@pytest.mark.parametrize(("products", "shown"), [(29, False), (30, True)])
async def test_the_yardstick_stands_beside_the_total(
    admin_client, bls, owner_conn, products: int, shown: bool
):  # Y11
    await _buy_again(admin_client, products)
    newest = await _index(owner_conn, LOCAL, 14, "3")
    await _index(owner_conn, US, 1, "0")  # this month alone: no year before, nor last time
    body = (await admin_client.get("/api/v1/price-changes")).json()
    assert (body["total"] is not None) is shown
    local, us = body["cpi"]
    assert (local["name"], local["national"]) == ("the Los Angeles area", False)
    assert (us["name"], us["national"]) == ("the US", True)
    assert local["month"] == newest.isoformat()
    assert local["compared_month"] == price_changes.months_before(newest, 12).isoformat()
    # 342 against 306, a year of 3 a month.
    assert local["year_change"] == "11.8"
    assert (us["year_change"], us["yardstick"]) == (None, None)
    if shown:
        assert Decimal(local["yardstick"]) > 0
    else:
        assert local["yardstick"] is None
    json.loads(json.dumps(body), parse_float=lambda s: pytest.fail(f"a float: {s}"))


async def test_off_and_not_fetched_yet_are_told_apart(admin_client, bls, monkeypatch):  # Y15
    assert (await admin_client.get("/api/v1/price-changes")).json()["cpi"] == []
    monkeypatch.setattr(get_settings(), "enable_cpi", False)
    assert (await admin_client.get("/api/v1/price-changes")).json()["cpi"] is None
    assert bls.asked == []  # opening the page never asks


async def test_the_migration_goes_down_and_up(owner_conn):  # Y23
    from app.core.db import dispose_engine

    there = "SELECT to_regclass('cpi_value') IS NOT NULL AND to_regclass('cpi_fetch') IS NOT NULL"
    run_alembic("downgrade", "0075")
    assert not await owner_conn.fetchval(there)
    run_alembic("upgrade", "head")
    assert await owner_conn.fetchval(there)
    await dispose_engine()  # pooled connections hold statements prepared against the old tables
