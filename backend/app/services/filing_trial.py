"""The trial of receipts that file themselves (22, 2Z).

```
file stage   ─▶ what the bar decided, and the store, date and total it would have filed
commit       ─▶ the store, date and total a person committed (filing_record.py)
trial()      ─▶ the two compared, in the order people committed: the count
```

Both are ``ingest_stage_result`` rows, which are append-only, so the count is always
worked out from them and never stored. Nothing here changes a purchase.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.ingest import filing_bar
from app.ingest.header import identifier_in_text, printed_dates
from app.models import IngestJob
from app.models.geo import Vendor, VendorLocation
from app.services import same_receipt
from app.services.filing_record import STAGE, household_day, values_of
from app.services.purchases import get_purchase, reading_check

# Receipts in a row that must be right before filing may be turned on (ruling R1).
TARGET = 30


async def _number_holders(db: AsyncSession, number: str | None, receipt_text: str) -> set[str]:
    """Every active location with the store number the model read, if it is printed."""
    wanted = (number or "").strip().lower()
    if not wanted or not identifier_in_text(wanted, receipt_text):
        return set()
    rows = await db.execute(
        select(VendorLocation.id, VendorLocation.receipt_identifiers)
        .join(Vendor, Vendor.id == VendorLocation.vendor_id)
        .where(
            VendorLocation.active.is_(True),
            Vendor.active.is_(True),
            func.cardinality(VendorLocation.receipt_identifiers) > 0,
        )
    )
    return {str(i) for i, numbers in rows if wanted in {n.strip().lower() for n in numbers}}


def _prints(candidate: dict[str, Any]) -> bool:
    evidence = candidate.get("evidence") or {}
    return evidence.get("identifier") is not None or evidence.get("phone") is not None


async def _store_evidence(
    db: AsyncSession, store_id: str | None, header: dict[str, Any], receipt_text: str
) -> filing_bar.StoreEvidence:
    candidates = (header.get("location") or {}).get("candidates") or []
    chosen = next((c for c in candidates if c["vendor_location_id"] == store_id), {})
    evidence = chosen.get("evidence") or {}
    return filing_bar.StoreEvidence(
        number_holders=await _number_holders(db, header.get("store_identifier"), receipt_text),
        merchant_fits=evidence.get("name_similarity") is not None,
        chosen_by_person=evidence.get("hint") == "person",
        printed_elsewhere=any(_prints(c) for c in candidates if c is not chosen),
        own_phone=evidence.get("phone") is not None,
    )


async def judge(
    db: AsyncSession, job: IngestJob, header: dict[str, Any], receipt_text: str
) -> dict[str, Any]:
    """What the bar makes of the job's draft, and the values it would have filed."""
    assert job.purchase_id is not None  # noqa: S101
    settings = get_settings()
    purchase = await get_purchase(db, job.purchase_id)
    values = values_of(purchase)
    flags = {*purchase.flags, *(f for line in purchase.lines for f in line.flags)}
    check = reading_check(purchase)
    reading = filing_bar.Reading(
        store_id=values["store"],
        store=await _store_evidence(db, values["store"], header, receipt_text),
        day=date.fromisoformat(values["date"]) if header.get("purchased_at") else None,
        printed_days={d for d, _ in printed_dates(receipt_text, settings.receipt_date_order)},
        year_guessed="year_from_upload" in (header.get("flags") or []),
        uploaded_on=date.fromisoformat(household_day(job.uploaded_at)),
        total_printed=check.printed is not None and "total_not_in_scan" not in flags,
        adds_up=check.trust == "adds_up",
        flags=flags,
        twins=len(await same_receipt.matches(db, purchase.id)),
    )
    return {
        "purchase_id": str(purchase.id),
        **filing_bar.judge(reading),
        "flags": sorted(flags),
        "values": values,
    }


# --- the count -----------------------------------------------------------------


@dataclass
class Wrong:
    """A receipt the bar would have filed wrongly, and what a person changed."""

    purchase_id: uuid.UUID
    differed: list[str]
    decided_at: datetime


@dataclass
class Trial:
    in_a_row: int = 0
    checked: int = 0  # receipts the bar judged
    met: int = 0
    waiting: int = 0  # met it, and nobody has committed them yet
    amounts_changed: int = 0
    phone_only: int = 0
    wrong: list[Wrong] = field(default_factory=list)  # newest first
    missed: dict[str, int] = field(default_factory=dict)  # by condition


@dataclass(frozen=True)
class Event:
    """One stored result: the bar's decision, or a person's commit."""

    stage: str
    at: datetime
    output: dict[str, Any]


def _differed(filed: dict[str, Any], committed: dict[str, Any]) -> list[str]:
    changed = [k for k in ("store", "date") if filed[k] != committed[k]]
    if Decimal(filed["total"]) != Decimal(committed["total"]):
        changed.append("total")
    return changed


def _amounts(values: dict[str, Any]) -> list[Decimal]:
    return sorted(Decimal(a) for a in values["items"])


def count(events: Iterable[Event]) -> Trial:
    """The trial from its stored results, oldest first. Pure.

    A receipt is right once, at its first commit, and wrong for good from the first
    commit that changes its store, date or total, which returns the count to zero.
    """
    judged: dict[str, dict[str, Any]] = {}
    committed: set[str] = set()
    right: set[str] = set()  # the ones in a row
    wrong: dict[str, Wrong] = {}
    amounts: set[str] = set()
    for event in events:
        key = event.output.get("purchase_id")
        if event.stage == STAGE:
            if key is not None and event.output.get("bar_version") == filing_bar.BAR_VERSION:
                judged[key] = event.output
            continue
        result = judged.get(key or "")
        if key is None or result is None or not result["met"]:
            continue
        first = key not in committed
        committed.add(key)
        if _amounts(result["values"]) != _amounts(event.output["values"]):
            amounts.add(key)
        differed = _differed(result["values"], event.output["values"])
        if key in wrong:
            continue
        if differed:
            wrong[key] = Wrong(uuid.UUID(key), differed, event.at)
            right.clear()
        elif first:
            right.add(key)
    missed = Counter(
        name
        for result in judged.values()
        for name, reason in result["conditions"].items()
        if reason is not None
    )
    met = {key for key, result in judged.items() if result["met"]}
    return Trial(
        in_a_row=len(right),
        checked=len(judged),
        met=len(met),
        waiting=len(met - committed),
        amounts_changed=len(amounts),
        phone_only=sum(bool(result["phone_only"]) for result in judged.values()),
        wrong=sorted(wrong.values(), key=lambda w: w.decided_at, reverse=True),
        missed={name: missed[name] for name in filing_bar.CONDITIONS if missed[name]},
    )


# A removed purchase counts neither way, so its results are left out; a draft that
# was deleted has no row to join.
_EVENTS = text("""
    SELECT r.stage, r.created_at, r.output
    FROM ingest_stage_result r
    JOIN purchase p ON p.id = CAST(r.output->>'purchase_id' AS uuid)
    WHERE r.stage IN ('file', 'committed') AND p.status <> 'voided'
    ORDER BY r.created_at, r.id
""")


async def trial(db: AsyncSession) -> Trial:
    rows = await db.execute(_EVENTS)
    return count(Event(r.stage, r.created_at, r.output) for r in rows)
