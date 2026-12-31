"""The Consumer Price Index, asked of the US Bureau of Labor Statistics (20, 2Y-2).

Off unless ``ENABLE_CPI`` is on. One request to one fixed host, holding series codes and
years and nothing about the household beyond the area it chose. The idle worker makes at
most one a day; the day is claimed in the database before asking, so a failure, a restart
or a second worker doesn't ask again.

The reply is untrusted. It is taken whole or not at all.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, StrictStr, StringConstraints, ValidationError
from sqlalchemy import delete, func, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import cpi_areas
from app.catalog.price_changes import months_before
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import CpiFetch, CpiValue

log = get_logger(__name__)

URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
USER_AGENT = "kitchen-erp/0.1 (self-hosted household kitchen system; CPI client)"
TIMEOUT_SECONDS = 30.0
MAX_BYTES = 1024 * 1024
YEARS_BACK = 3  # and the current one: a 12-month period and a 24-month look back
ASK_EVERY = timedelta(days=1)

# Tests put an ``httpx.MockTransport`` here.
http_transport: httpx.AsyncBaseTransport | None = None


class CpiError(Exception):
    """Why nothing was stored, in words for a log or a terminal."""


class _Point(BaseModel):
    year: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9]{4}$")]
    period: Annotated[str, StringConstraints(strict=True, pattern=r"^M(0[1-9]|1[0-2])$")]
    # "-" is a month BLS didn't publish.
    value: Annotated[
        str, StringConstraints(strict=True, pattern=r"^(-|[0-9]{1,6}(\.[0-9]{1,3})?)$")
    ]

    @property
    def month(self) -> date:
        return date(int(self.year), int(self.period[1:]), 1)


class _Series(BaseModel):
    seriesID: StrictStr
    data: list[_Point]


class _Results(BaseModel):
    series: list[_Series]


class _Reply(BaseModel):
    status: Literal["REQUEST_SUCCEEDED"]
    Results: _Results


@dataclass(frozen=True, slots=True)
class Area:
    """An area's stored figures."""

    code: str
    name: str
    index: dict[date, Decimal]
    retrieved_at: datetime


def _today() -> date:
    return datetime.now(ZoneInfo(get_settings().household_timezone)).date()


def areas() -> list[str]:
    """The area codes shown: the household's own first, when it has one, then the US."""
    local = get_settings().cpi_area
    return [*([local] if local else []), cpi_areas.NATIONAL]


def parse(raw: bytes, wanted: Sequence[str], years: range) -> dict[str, dict[date, Decimal]]:
    """The reply's values by series, or ``CpiError`` for anything that isn't as expected."""
    try:
        reply = _Reply.model_validate(json.loads(raw, parse_float=Decimal))
    except (ValueError, RecursionError) as exc:
        kind = "not in the expected form" if isinstance(exc, ValidationError) else "unreadable"
        raise CpiError(f"The reply from BLS was {kind}.") from exc
    out: dict[str, dict[date, Decimal]] = {}
    for series in reply.Results.series:
        if series.seriesID not in wanted or series.seriesID in out:
            raise CpiError("The reply from BLS held a series that wasn't asked for.")
        if any(int(p.year) not in years for p in series.data):
            raise CpiError("The reply from BLS held a year that wasn't asked for.")
        if len({p.month for p in series.data}) != len(series.data):
            raise CpiError("The reply from BLS held a month twice.")
        values = {p.month: Decimal(p.value) for p in series.data if p.value != "-"}
        if not values or any(v <= 0 for v in values.values()):
            raise CpiError("The reply from BLS held a series with no usable values.")
        out[series.seriesID] = values
    if set(out) != set(wanted):
        raise CpiError("The reply from BLS left out a series that was asked for.")
    return out


async def _ask(wanted: Sequence[str], years: range) -> bytes:
    body = {"seriesid": list(wanted), "startyear": str(years[0]), "endyear": str(years[-1])}
    client = httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
        transport=http_transport,
        follow_redirects=False,
    )
    try:
        async with (
            asyncio.timeout(TIMEOUT_SECONDS),
            client,
            client.stream("POST", URL, json=body) as response,
        ):
            if response.status_code != 200:
                raise CpiError(f"BLS answered with HTTP {response.status_code}.")
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                raw += chunk
                if len(raw) > MAX_BYTES:
                    raise CpiError("The reply from BLS was larger than 1 MB.")
            return bytes(raw)
    except (httpx.HTTPError, TimeoutError) as exc:
        raise CpiError(f"Couldn't reach BLS ({type(exc).__name__}).") from exc


async def _claim(db: AsyncSession) -> bool:
    """Take the day's one request, before making it. Committed, so nothing can undo it."""
    ask = upsert(CpiFetch).values(id=1, asked_at=func.now())
    taken = await db.execute(
        ask.on_conflict_do_update(
            index_elements=[CpiFetch.id],
            set_={"asked_at": func.now()},
            where=CpiFetch.asked_at <= func.now() - ASK_EVERY,
        ).returning(CpiFetch.id)
    )
    got = taken.first() is not None
    await db.commit()
    return got


async def _up_to_date(db: AsyncSession, wanted: Sequence[str]) -> bool:
    """Whether every series already has last month, the newest there can be."""
    newest = await db.execute(
        select(CpiValue.series_id, func.max(CpiValue.month))
        .where(CpiValue.series_id.in_(wanted))
        .group_by(CpiValue.series_id)
    )
    have = dict(newest.tuples().all())
    last_month = months_before(_today().replace(day=1), 1)
    return all(s in have and have[s] >= last_month for s in wanted)


async def fetch(db: AsyncSession) -> int:
    """Ask now and replace what is stored; the number of values. ``CpiError`` stores nothing.

    The day's limit holds here too: a person asking twice is still one request.
    """
    if not await _claim(db):
        raise CpiError("BLS was already asked in the last 24 hours, and once a day is the limit.")
    return await _fetch(db)


async def _fetch(db: AsyncSession) -> int:
    wanted = [cpi_areas.series_id(a) for a in areas()]
    this_year = _today().year
    years = range(this_year - YEARS_BACK, this_year + 1)
    found = parse(await _ask(wanted, years), wanted, years)
    at = datetime.now(UTC)
    rows = [
        {"series_id": s, "month": month, "value": value, "retrieved_at": at}
        for s, values in found.items()
        for month, value in values.items()
    ]
    # Whole series, in one transaction: BLS sometimes moves one to a new base period, and
    # a mix of old and new values would be silently wrong.
    await db.execute(delete(CpiValue).where(CpiValue.series_id.in_(wanted)))
    await db.execute(insert(CpiValue), rows)
    await db.commit()
    return len(rows)


async def fetch_if_due(db: AsyncSession) -> int | None:
    """The idle worker's look: None when it is off, up to date, or asked within a day."""
    if not get_settings().enable_cpi:
        return None
    if await _up_to_date(db, [cpi_areas.series_id(a) for a in areas()]):
        return None
    if not await _claim(db):
        return None
    return await _fetch(db)


async def stored(db: AsyncSession) -> list[Area]:
    """The figures to show, the household's own area first; empty when the CPI is off."""
    if not get_settings().enable_cpi:
        return []
    out = []
    for code in areas():
        rows = await db.execute(
            select(CpiValue.month, CpiValue.value, CpiValue.retrieved_at).where(
                CpiValue.series_id == cpi_areas.series_id(code)
            )
        )
        found = rows.all()
        if found:
            out.append(
                Area(
                    code=code,
                    name=cpi_areas.NAMES[code],
                    index={r.month: r.value for r in found},
                    retrieved_at=max(r.retrieved_at for r in found),
                )
            )
    return out
