"""Receipt upload, ingest job queries, retry, and conversion to manual entry.

The image is stored content-addressed at ``<RECEIPTS_PATH>/<aa>/<bb>/<sha256>.<ext>``
where the extension comes from the sniffed MIME type, never from the client's
file name or declared content type. A photo is stored without its metadata (#221),
so ``sha256`` is the stored file's digest and ``upload_sha256`` the uploaded
file's. A second upload of the same file returns the existing document and job
(criterion 16).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.ids import new_id
from app.core.logging import get_logger
from app.ingest import formats
from app.ingest.stages import RUNNABLE_STAGES, STAGE_ORDER, latest_results
from app.models import (
    AppUser,
    IngestJob,
    IngestStageResult,
    Purchase,
    PurchaseLine,
    ReceiptDocument,
)
from app.models.geo import point_expr
from app.services import image_metadata, store_proposals, upload_batches

log = get_logger(__name__)

_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}


def sniff_mime(data: bytes) -> str | None:
    """The MIME type from the bytes themselves; None when it is not an accepted type.

    Every type this can return is a row in :data:`app.ingest.formats.FORMATS`;
    the test suite holds the two to each other.
    """
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in _HEIC_BRANDS:
        return "image/heic"
    return None


def relative_path(sha256: str, mime: str) -> str:
    # app.ingest.formats is the single table: what the door accepts, what the file
    # is stored as, and what the OCR stage can read all come from it, so they
    # cannot drift apart the way they did in issue #13.
    return f"{sha256[:2]}/{sha256[2:4]}/{sha256}.{formats.EXTENSIONS[mime]}"


@dataclass(frozen=True)
class StoreHint:
    """The store a phone filed a receipt under, and how it was chosen (19, 6A)."""

    location_id: uuid.UUID
    source: str


@dataclass
class UploadResult:
    document: ReceiptDocument
    job: IngestJob
    created: bool
    # The same file was removed before and is now being read again (#74).
    revived: bool = False
    # The upload batch this file was counted in (issue 122).
    batch_id: uuid.UUID | None = None


async def _purchase_was_removed(db: AsyncSession, job: IngestJob) -> bool:
    """A finished read whose purchase has since been removed (voided)."""
    if job.status != "done" or job.purchase_id is None:
        return False
    purchase = await db.get(Purchase, job.purchase_id)
    return purchase is not None and purchase.status == "voided"


async def upload_receipt(  # noqa: PLR0915
    db: AsyncSession,
    *,
    user: AppUser,
    data: bytes,
    ocr_text: str | None,
    captured_at: datetime | None,
    lat: Decimal | None,
    lon: Decimal | None,
    batch_id: uuid.UUID | None = None,
    store: StoreHint | None = None,
    new_store: store_proposals.NewStore | None = None,
) -> UploadResult:
    """Store and queue one receipt, counting it in its upload batch.

    Without ``batch_id`` the file is a batch of one. With one, the batch must
    exist; it was opened by the browser with the number of files chosen.

    With ``new_store`` the position goes on its proposal and not on the receipt, where
    it would count as nearness to the shop next door (19, 6D).
    """
    settings = get_settings()
    if len(data) > settings.receipt_max_bytes:
        raise ApiError(413, "payload_too_large", "The receipt image exceeds the size limit.")
    if not data:
        raise ApiError(422, "validation_error", "The image is empty.")
    mime = sniff_mime(data)
    if mime is None:
        raise ApiError(
            415,
            "unsupported_media_type",
            f"Accepted receipt formats are {formats.accepted_labels()}.",
        )
    if (lat is None) != (lon is None):
        raise ApiError(422, "validation_error", "lat and lon must be given together.")
    if lat is not None and lon is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ApiError(422, "validation_error", "lat/lon are outside the valid range.")

    if batch_id is not None:
        batch_id = (await upload_batches.get_batch(db, batch_id)).id
    else:
        batch_id = (await upload_batches.create_batch(db, user=user, file_count=1)).id

    # Stored without its metadata (#221): a photo taken at home keeps no coordinates.
    upload_digest = hashlib.sha256(data).hexdigest()
    try:
        stripped = image_metadata.strip(data, mime)
    except image_metadata.Unreadable:
        raise ApiError(
            422, "image_unreadable", "This photo can't be read. Take it again and upload that."
        ) from None
    data, mime = stripped.data, stripped.mime
    digest = hashlib.sha256(data).hexdigest()
    existing = await _same_file(db, digest, upload_digest)
    if existing is not None:
        job = (
            await db.execute(
                select(IngestJob)
                .where(IngestJob.receipt_document_id == existing.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        removed = job.status == "discarded" or await _purchase_was_removed(db, job)
        if not removed:
            await upload_batches.record(db, batch_id, job, "already_seen")
            await db.commit()
            await db.refresh(job)
            return UploadResult(existing, job, created=False, batch_id=batch_id)
        # Removed before: a discarded read's photo was deleted with it, and a
        # removed purchase is voided and read-only. Uploading it again is the way
        # back, so it is stored again and read from the start into a new draft;
        # the voided purchase stays as the record of the prices it voided, and
        # the earlier stage results stay (append-only) with the new ones after.
        moved_from = _restore(existing, data, mime, digest, upload_digest)
        if store is not None or new_store is not None:
            filed = await _file_under(db, user, store, new_store, lat, lon)
            existing.capture_location_id = filed.location_id
            existing.capture_location_source = filed.source
            existing.store_proposal_id = filed.proposal_id
            if new_store is not None:
                existing.capture_geo = None
        job.purchase_id = None
        job.status = "pending"
        job.stage = "captured"
        job.attempts = 0
        job.last_error = None
        job.last_error_detail = None
        job.next_attempt_at = None
        job.locked_at = None
        job.locked_by = None
        # Lists show when it was sent to be read this time, not its first upload.
        job.uploaded_at = func.now()
        await upload_batches.record(db, batch_id, job, "revived")
        await db.commit()
        if moved_from is not None:
            moved_from.unlink(missing_ok=True)  # only once the new address is committed
        await db.refresh(job)
        log.info("removed receipt uploaded again", extra={"job_id": str(job.id)})
        return UploadResult(existing, job, created=False, revived=True, batch_id=batch_id)

    rel = relative_path(digest, mime)
    _store(Path(settings.receipts_path) / rel, data)

    filed = await _file_under(db, user, store, new_store, lat, lon)
    here = point_expr(lat, lon) if lat is not None and lon is not None else None
    document = ReceiptDocument(
        id=new_id(),
        sha256=digest,
        upload_sha256=upload_digest,
        image_path=rel,
        mime=mime,
        bytes=len(data),
        captured_at=captured_at,
        capture_geo=here if new_store is None else None,
        capture_location_id=filed.location_id,
        capture_location_source=filed.source,
        store_proposal_id=filed.proposal_id,
        client_ocr_text=ocr_text if ocr_text and ocr_text.strip() else None,
        uploaded_by=user.id,
    )
    job = IngestJob(
        id=new_id(),
        receipt_document_id=document.id,
        stage="captured",
        status="pending",
        attempts=0,
    )
    db.add(document)
    await db.flush()  # the job's FK needs the document row first
    db.add(job)
    await db.flush()
    await upload_batches.record(db, batch_id, job, "new")
    await db.commit()
    await db.refresh(document)
    await db.refresh(job)
    log.info("receipt uploaded", extra={"document_id": str(document.id), "job_id": str(job.id)})
    return UploadResult(document, job, created=True, batch_id=batch_id)


@dataclass(frozen=True)
class _Filed:
    """Where a phone says a receipt belongs: a store, a new store, or neither."""

    location_id: uuid.UUID | None = None
    source: str | None = None
    proposal_id: uuid.UUID | None = None


async def _file_under(
    db: AsyncSession,
    user: AppUser,
    store: StoreHint | None,
    new_store: store_proposals.NewStore | None,
    lat: Decimal | None,
    lon: Decimal | None,
) -> _Filed:
    if new_store is None:
        return _Filed() if store is None else _Filed(store.location_id, store.source)
    proposal = await store_proposals.receive(db, user=user, new=new_store, lat=lat, lon=lon)
    # A person already said which store this is, so a late receipt goes there.
    known = await store_proposals.decided_store(db, proposal)
    return _Filed(known, None if known is None else "person", proposal.id)


async def _same_file(db: AsyncSession, digest: str, upload_digest: str) -> ReceiptDocument | None:
    """The receipt this file was uploaded as before, if any.

    Three ways to match: the stored file is these stripped bytes; it is the file
    exactly as uploaded (a receipt stored before 0032); or it was stored stripped
    from this very upload. A match on the stored bytes wins.
    """
    rows = (
        (
            await db.execute(
                select(ReceiptDocument).where(
                    or_(
                        ReceiptDocument.sha256.in_((digest, upload_digest)),
                        ReceiptDocument.upload_sha256 == upload_digest,
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    return next((r for r in rows if r.sha256 == digest), rows[0] if rows else None)


def _restore(
    document: ReceiptDocument, data: bytes, mime: str, digest: str, upload_digest: str
) -> Path | None:
    """Write a revived receipt's file back, stripped (#221).

    A receipt stored before 0032 kept its metadata under the upload's digest; it
    moves to the stripped file's address. Returns the old file, for the caller to
    delete after the commit.
    """
    root = Path(get_settings().receipts_path)
    if document.sha256 == digest:
        _store(root / document.image_path, data)
        return None
    old = root / document.image_path
    rel = relative_path(digest, mime)
    _store(root / rel, data)
    document.upload_sha256 = document.upload_sha256 or (
        document.sha256 if document.sha256 == upload_digest else upload_digest
    )
    document.sha256 = digest
    document.image_path = rel
    document.mime = mime
    document.bytes = len(data)
    return old if old != root / rel else None


def _store(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        tmp = target.with_suffix(target.suffix + f".{uuid.uuid4().hex}.part")
        tmp.write_bytes(data)
        tmp.replace(target)


async def get_document(db: AsyncSession, document_id: uuid.UUID) -> ReceiptDocument:
    document = await db.get(ReceiptDocument, document_id)
    if document is None:
        raise ApiError(404, "not_found", "Receipt document not found.")
    return document


async def get_job(db: AsyncSession, job_id: uuid.UUID, *, lock: bool = False) -> IngestJob:
    job = await db.get(IngestJob, job_id, populate_existing=True, with_for_update=lock or None)
    if job is None:
        raise ApiError(404, "not_found", "Ingest job not found.")
    return job


def _not_discarded(job: IngestJob) -> None:
    """A removed receipt comes back only by uploading it again."""
    if job.status == "discarded":
        raise ApiError(
            409, "receipt_removed", "This receipt was removed. Upload it again to read it."
        )


async def job_for_document(db: AsyncSession, document_id: uuid.UUID) -> IngestJob | None:
    return (
        await db.execute(select(IngestJob).where(IngestJob.receipt_document_id == document_id))
    ).scalar_one_or_none()


async def stage_results_for(db: AsyncSession, job_id: uuid.UUID) -> list[IngestStageResult]:
    """Latest result per stage, in pipeline order."""
    latest = await latest_results(db, job_id)
    return [latest[s] for s in STAGE_ORDER if s in latest]


async def list_jobs(
    db: AsyncSession,
    *,
    status: str | None = None,
    stage: str | None = None,
    cursor: uuid.UUID | None = None,
    limit: int = 50,
) -> tuple[list[IngestJob], uuid.UUID | None]:
    # Removed receipts are not shown anywhere (#74).
    stmt = (
        select(IngestJob)
        .where(IngestJob.status != "discarded")
        .order_by(IngestJob.id.desc())
        .limit(limit + 1)
    )
    if status is not None:
        stmt = stmt.where(IngestJob.status == status)
    if stage is not None:
        stmt = stmt.where(IngestJob.stage == stage)
    if cursor is not None:
        stmt = stmt.where(IngestJob.id < cursor)
    rows = list((await db.execute(stmt)).scalars())
    next_cursor = rows[limit - 1].id if len(rows) > limit else None
    return rows[:limit], next_cursor


async def retry_job(db: AsyncSession, job_id: uuid.UUID) -> IngestJob:
    """A failed job goes back to pending at the stage that failed (criterion 25)."""
    job = await get_job(db, job_id, lock=True)
    _not_discarded(job)
    if job.status != "failed":
        raise ApiError(409, "job_not_failed", "Only a failed job can be retried.")
    if job.stage not in RUNNABLE_STAGES:
        raise ApiError(409, "job_not_runnable", "This job's stage is not run by the worker.")
    job.status = "pending"
    job.attempts = 0
    job.last_error = None
    job.last_error_detail = None
    job.next_attempt_at = None
    job.locked_at = None
    job.locked_by = None
    await db.commit()
    await db.refresh(job)
    return job


async def convert_to_manual(
    db: AsyncSession, job_id: uuid.UUID, user: AppUser
) -> tuple[IngestJob, Purchase]:
    """Give up on automatic parsing: a draft manual purchase linked to the document.

    Reuses the job's draft receipt purchase when one exists (its lines are
    dropped and its source becomes ``manual``), so no orphan draft is left
    behind; otherwise creates one from what the header stage found. The job
    ends ``done`` at ``committed`` with ``purchase_id`` set.
    """
    job = await get_job(db, job_id, lock=True)
    _not_discarded(job)
    if job.status in ("done", "running"):
        raise ApiError(409, "job_not_convertible", "This job is running or already finished.")
    document = await get_document(db, job.receipt_document_id)
    latest = await latest_results(db, job.id)
    header = latest["header"].output if "header" in latest else {}
    location = header.get("location") or {}
    purchased_at = (
        datetime.fromisoformat(header["purchased_at"])
        if header.get("purchased_at")
        else document.captured_at or document.created_at or datetime.now(UTC)
    )
    total = Decimal(str(header["total"])) if header.get("total") is not None else Decimal("0")
    vendor_location_id = (
        uuid.UUID(location["vendor_location_id"]) if location.get("vendor_location_id") else None
    )

    purchase = await db.get(Purchase, job.purchase_id) if job.purchase_id is not None else None
    if purchase is not None and purchase.status == "draft":
        await db.execute(delete(PurchaseLine).where(PurchaseLine.purchase_id == purchase.id))
        purchase.source = "manual"
        purchase.flags = [f for f in purchase.flags if f != "reconcile_mismatch"]
    else:
        purchase = Purchase(
            id=new_id(),
            vendor_location_id=vendor_location_id,
            receipt_document_id=document.id,
            purchased_at=purchased_at,
            subtotal=Decimal(str(header["subtotal"]))
            if header.get("subtotal") is not None
            else None,
            tax=Decimal(str(header["tax"])) if header.get("tax") is not None else None,
            total=total,
            status="draft",
            source="manual",
            entered_by=user.id,
            flags=[],
        )
        db.add(purchase)
        await db.flush()  # the purchase row must exist before the job points at it
        job.purchase_id = purchase.id
    job.stage = "committed"
    job.status = "done"
    job.last_error = None
    job.last_error_detail = None
    job.next_attempt_at = None
    job.locked_at = None
    job.locked_by = None
    await db.commit()
    await db.refresh(job)
    await db.refresh(purchase)
    return job, purchase
