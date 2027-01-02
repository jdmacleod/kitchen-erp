"""What a person committed, kept beside what the bar would have filed (22, 2Z).

Apart from ``filing_trial.py``, which judges and counts, because every path that
commits a purchase calls it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.ingest import filing_bar
from app.models import IngestJob, IngestStageResult, Purchase

STAGE = "file"
COMMITTED = "committed"


def household_day(moment: datetime) -> str:
    zone = ZoneInfo(get_settings().household_timezone)
    return moment.astimezone(zone).date().isoformat()


def values_of(purchase: Purchase) -> dict[str, Any]:
    """What is compared: the store, the household's date, the total, the item amounts."""
    store = purchase.vendor_location_id
    return {
        "store": None if store is None else str(store),
        "date": household_day(purchase.purchased_at),
        "total": str(purchase.total),
        "items": sorted(str(ln.line_total) for ln in purchase.lines if ln.line_kind == "item"),
    }


async def note_commit(db: AsyncSession, purchase: Purchase) -> None:
    """Keep what a person committed, for a receipt the bar judged. No commit here."""
    job_id = await db.scalar(
        select(IngestStageResult.job_id)
        .join(IngestJob, IngestJob.id == IngestStageResult.job_id)
        .where(IngestJob.purchase_id == purchase.id, IngestStageResult.stage == STAGE)
        .limit(1)
    )
    if job_id is None:
        return
    db.add(
        IngestStageResult(
            job_id=job_id,
            stage=COMMITTED,
            adapter="person",
            adapter_version=str(filing_bar.BAR_VERSION),
            output={"purchase_id": str(purchase.id), "values": values_of(purchase)},
            duration_ms=0,
        )
    )
