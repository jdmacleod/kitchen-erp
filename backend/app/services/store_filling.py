"""What the server works out about a new store a phone reported (docs/spec/19, 6D).

Once a receipt of the proposal has been read, its printed name, address, phone and
store number are taken, then the map extract's shop and, when it is enabled,
OpenStreetMap's. Every value says where it came from, and a person accepts or changes
them: nothing here writes a vendor or a location.

Printed text is untrusted. A value that the store's edit form would refuse is left
out, and none is ever more than a value in a field.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from sqlalchemy import bindparam, func, or_, select, text, true
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Text

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.models import IngestJob, IngestStageResult, ReceiptDocument, StoreProposal
from app.models.geo import Place, Vendor, VendorLocation, point_expr
from app.models.store_proposals import PROPOSAL_OPEN
from app.services import osm, place_search
from app.services import phone as phones
from app.services.store_codes import MAX_CODE_LENGTH, store_line
from app.services.store_proposals import clean_name, close_as

log = get_logger(__name__)

# How far from the phone a shop may be and still be the one it stood in.
NEAR_M = Decimal(150)
# A poor fix widens that, up to this much.
MAX_SLACK_M = Decimal(150)
ADDRESS_MAX = 500
# OpenStreetMap's server is told a corner of a grid about 110 m wide, not where the
# phone stood; the search reaches further to make up for it.
GRID = Decimal("0.001")
GRID_SLACK_M = Decimal(100)


@dataclass(frozen=True)
class Printed:
    """What one receipt's header says about its store."""

    name: str | None = None
    address: str | None = None
    phone: str | None = None
    store_number: str | None = None
    # A store the household has after all, by a number only that store prints.
    known_location_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Seen:
    """Where the phone was, and how far away the shop may be."""

    lat: Decimal
    lon: Decimal
    reach_m: Decimal


@dataclass(frozen=True)
class Known:
    """Stores the household has that this may be (19, 6D)."""

    # The same chain: accepting makes a location of it, not a second vendor.
    vendor_id: uuid.UUID | None = None
    # A store of a like name right there: probably this one.
    location_id: uuid.UUID | None = None


@dataclass
class _Draft:
    values: dict[str, dict[str, Any]] = field(default_factory=dict)

    def offer(self, name: str, value: Any, source: str) -> None:
        """The first source to have a value wins."""
        if value is not None and name not in self.values:
            self.values[name] = {"value": value, "source": source}


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def printed_on(header: dict[str, Any], receipt_text: str) -> Printed:
    """The store's fields from a header stage's output, each checked as the form does."""
    address = " ".join(
        "".join(
            c if c.isprintable() else " " for c in _text(header.get("address_text")) or ""
        ).split()
    )
    phone = (_text(header.get("phone_text")) or "").strip()
    code = (_text(header.get("store_identifier")) or "").strip()
    numbered = 0 < len(code) <= MAX_CODE_LENGTH and store_line(code, receipt_text) is not None
    location = header.get("location") or {}
    known = location.get("vendor_location_id") if location.get("matched") else None
    return Printed(
        name=clean_name(_text(header.get("merchant_name"))),
        address=address if 0 < len(address) <= ADDRESS_MAX else None,
        phone=phone if phone and phones.phone_error(phone) is None else None,
        store_number=code if numbered else None,
        known_location_id=None if known is None else uuid.UUID(str(known)),
    )


# --- like names ---------------------------------------------------------------------------------

# Alike as a whole, or one name inside the other: "Quillfish" and "QUILLFISH FRESH FOODS".
_ALIKE = text(
    """
    SELECT f.i - 1
    FROM unnest(:found) WITH ORDINALITY AS f(name, i), unnest(:names) AS w(name)
    WHERE similarity(f.name, w.name) >= 0.5
       OR strict_word_similarity(f.name, w.name) >= 0.8
       OR strict_word_similarity(w.name, f.name) >= 0.8
    GROUP BY f.i ORDER BY max(similarity(f.name, w.name)) DESC, f.i
    """
).bindparams(bindparam("found", type_=ARRAY(Text)), bindparam("names", type_=ARRAY(Text)))


async def alike(db: AsyncSession, names: list[str], found: list[str]) -> list[int]:
    """Which of ``found`` are like any of ``names``, the likest first."""
    if not names or not found:
        return []
    rows = await db.execute(_ALIKE, {"found": found, "names": names})
    return [int(i) for i in rows.scalars()]


# --- the map and OpenStreetMap ------------------------------------------------------------------


async def _map_shop(db: AsyncSession, seen: Seen, names: list[str]) -> place_search.PlaceHit | None:
    """The map's shop of a like name near the phone. With no name to go by, the only
    food shop there, if there is just one."""
    try:
        hits = await asyncio.to_thread(
            place_search.pois_within,
            get_settings().tiles_path,
            float(seen.lat),
            float(seen.lon),
            float(seen.reach_m),
        )
    except ApiError:  # no map extract is installed
        return None
    except Exception as exc:  # a damaged one must not cost the proposal its other fields
        log.warning("map extract unreadable", extra={"error": type(exc).__name__})
        return None
    if names:
        found = await alike(db, names, [h.name for h in hits])
        return hits[found[0]] if found else None
    shops = [h for h in hits if h.detail in osm.KIND_GUESS]
    return shops[0] if len(shops) == 1 else None


async def _osm_shop(db: AsyncSession, seen: Seen, names: list[str]) -> osm.OsmCandidate | None:
    """OpenStreetMap's shop of a like name, when the household has turned that on."""
    if not get_settings().enable_overpass or not names:
        return None
    lat, lon = (v.quantize(GRID, rounding=ROUND_HALF_EVEN) for v in (seen.lat, seen.lon))
    try:
        shops = await osm.candidates_around("new-store", lat, lon, int(seen.reach_m + GRID_SLACK_M))
    except ApiError as exc:  # busy or unreachable: those fields stay blank
        log.info("openstreetmap not asked", extra={"reason": exc.code})
        return None
    # The search was wider than the phone's surroundings, and in no order of distance.
    here = (float(seen.lat), float(seen.lon))
    placed = [(place_search.distance_m(here, (float(s.lat), float(s.lon))), s) for s in shops]
    near = sorted((p for p in placed if p[0] <= seen.reach_m), key=lambda p: p[0])
    named = [s for _, s in near if s.name]
    found = await alike(db, names, [s.name or "" for s in named])
    return named[found[0]] if found else None


# --- what the household already has -------------------------------------------------------------


async def known_store(db: AsyncSession, proposal: StoreProposal) -> Known:
    """Worked out when asked, since vendors are renamed, closed and added meanwhile."""
    name = (proposal.proposed.get("name") or {}).get("value") or proposal.name
    if not isinstance(name, str):
        return Known()
    vendors = list(
        await db.execute(
            select(Vendor.id, Vendor.name).where(Vendor.active.is_(True)).order_by(Vendor.name)
        )
    )
    like = await alike(db, [name], [v.name for v in vendors])
    there = None
    if proposal.lat is not None and proposal.lon is not None:
        here = point_expr(proposal.lat, proposal.lon)
        near = list(
            await db.execute(
                select(VendorLocation.id, VendorLocation.name, Vendor.name)
                .join(Vendor, Vendor.id == VendorLocation.vendor_id)
                .join(Place, Place.id == VendorLocation.place_id)
                .where(
                    VendorLocation.active.is_(True),
                    Vendor.active.is_(True),
                    func.ST_DWithin(Place.geom, here, NEAR_M),
                )
                .order_by(func.ST_Distance(Place.geom, here))
            )
        )
        both = await alike(db, [name], [n for row in near for n in (row[1], row[2])])
        there = near[both[0] // 2][0] if both else None
    return Known(vendor_id=vendors[like[0]].id if like else None, location_id=there)


# --- filling in ---------------------------------------------------------------------------------

# A failed attempt is kept as a result too, and says nothing about the receipt.
_IS_READING = IngestStageResult.output["ok"].astext.is_distinct_from("false")
_HEADER_READ = (
    select(IngestStageResult.id)
    .where(
        IngestStageResult.job_id == IngestJob.id, IngestStageResult.stage == "header", _IS_READING
    )
    .exists()
)
# A receipt says all it will once its header is read, or reading it has failed.
_SPOKEN = (IngestJob.status != "discarded") & or_(IngestJob.status == "failed", _HEADER_READ)


def _jobs(proposal_id: Any) -> Any:
    return (
        select(IngestJob)
        .join(ReceiptDocument, ReceiptDocument.id == IngestJob.receipt_document_id)
        .where(ReceiptDocument.store_proposal_id == proposal_id, _SPOKEN)
        .order_by(ReceiptDocument.created_at, ReceiptDocument.id)
    )


def _count(condition: Any) -> Any:
    return (
        select(func.count())
        .select_from(IngestJob)
        .join(ReceiptDocument, ReceiptDocument.id == IngestJob.receipt_document_id)
        .where(ReceiptDocument.store_proposal_id == StoreProposal.id, _SPOKEN, condition)
        .correlate(StoreProposal)
        .scalar_subquery()
    )


# How many times its receipts' headers have been read. Each reading adds a result, so
# "Transcribe again" changes it as a new receipt does.
_READINGS = (
    select(func.count())
    .select_from(IngestStageResult)
    .join(IngestJob, IngestJob.id == IngestStageResult.job_id)
    .join(ReceiptDocument, ReceiptDocument.id == IngestJob.receipt_document_id)
    .where(
        ReceiptDocument.store_proposal_id == StoreProposal.id,
        IngestStageResult.stage == "header",
        _IS_READING,
        IngestJob.status != "discarded",
    )
    .correlate(StoreProposal)
    .scalar_subquery()
)


async def _next(db: AsyncSession) -> tuple[StoreProposal, int] | None:
    """A proposal whose receipts have been read since, or that has had its first word:
    a receipt that can't be read still leaves the position and any typed name."""
    headers = _READINGS
    found = await db.execute(
        select(StoreProposal, headers)
        .where(
            StoreProposal.status.in_(PROPOSAL_OPEN),
            or_(
                StoreProposal.receipts_read != headers,
                (StoreProposal.status == "waiting") & (_count(true()) > 0),
            ),
        )
        .order_by(StoreProposal.created_at, StoreProposal.id)
        .limit(1)
    )
    row = found.first()
    return None if row is None else (row[0], int(row[1]))


async def _printed(db: AsyncSession, proposal_id: uuid.UUID) -> list[Printed]:
    """What each of its receipts says, the first uploaded first."""
    out = []
    for job in (await db.execute(_jobs(proposal_id))).scalars().all():
        rows = await db.scalars(
            select(IngestStageResult)
            .where(
                IngestStageResult.job_id == job.id,
                IngestStageResult.stage.in_(("header", "ocr")),
                _IS_READING,
            )
            .order_by(IngestStageResult.created_at, IngestStageResult.id)
        )
        latest = {r.stage: r.output for r in rows}  # the last of each
        header = latest.get("header", {})
        read = latest.get("ocr", {}).get("text")
        out.append(printed_on(header, _text(read) or ""))
    return out


async def propose(
    db: AsyncSession, name: str | None, seen: Seen | None, receipts: list[Printed]
) -> dict[str, Any]:
    """The proposed fields: the person's, then the receipts', then the maps'."""
    draft = _Draft()
    draft.offer("name", name, "person")
    for receipt in receipts:
        for key in ("name", "address", "phone", "store_number"):
            draft.offer(key, getattr(receipt, key), "receipt")
    names = list(dict.fromkeys(n for n in (name, *(r.name for r in receipts)) if n))
    if seen is not None:
        on_map = await _map_shop(db, seen, names)
        if on_map is not None:
            draft.offer("name", clean_name(on_map.name), "map")
            pin = {"lat": f"{on_map.lat:.6f}", "lon": f"{on_map.lon:.6f}"}
            draft.offer("pin", pin, "map")
            draft.offer("kind", osm.KIND_GUESS.get(on_map.detail or ""), "map")
        shop = await _osm_shop(db, seen, names or ([on_map.name] if on_map else []))
        if shop is not None:
            for key in ("address", "phone", "opening_hours", "website"):
                draft.offer(key, getattr(shop, key), "osm")
            draft.offer("kind", shop.kind_guess, "osm")
    draft.offer("kind", "independent", "default")
    return draft.values


def _seen(proposal: StoreProposal) -> Seen | None:
    if proposal.lat is None or proposal.lon is None:
        return None
    return Seen(
        proposal.lat, proposal.lon, NEAR_M + min(proposal.accuracy_m or Decimal(0), MAX_SLACK_M)
    )


async def fill_once(db: AsyncSession) -> bool:
    """Fill in one proposal with a receipt read since it was last filled in."""
    found = await _next(db)
    if found is None:
        await db.rollback()
        return False
    proposal, headers = found
    proposal_id, name, seen = proposal.id, proposal.name, _seen(proposal)
    receipts = await _printed(db, proposal_id)
    await db.commit()  # nothing is held open while a map server is asked
    known = {r.known_location_id for r in receipts if r.known_location_id is not None}
    proposed = {} if len(known) == 1 else await propose(db, name, seen, receipts)
    await db.commit()
    # A person may have decided it meanwhile, which stands.
    locked = (
        await db.execute(
            select(StoreProposal)
            .where(StoreProposal.id == proposal_id, StoreProposal.status.in_(PROPOSAL_OPEN))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if locked is not None:
        now = await db.scalar(select(_READINGS).where(StoreProposal.id == proposal_id))
        if now != headers:  # another receipt was read meanwhile: start again with it
            await db.rollback()
            return True
        locked.receipts_read = headers
        if len(known) == 1:
            await close_as(db, locked, "matched", known.pop(), None)
        else:
            locked.proposed = proposed
            locked.status = "ready"
    await db.commit()
    log.info("store proposal filled in", extra={"proposal_id": str(proposal_id)})
    return True
