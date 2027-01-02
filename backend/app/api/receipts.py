"""Receipt upload and ingest job status (Phase 2C)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, Response

from app.api.deps import CurrentUser, DbSession, scoped_user
from app.core.errors import ApiError
from app.core.idempotency import HEADER, IdempotencyGuard
from app.ingest.paths import document_path
from app.models import AppUser
from app.schemas.receipts import (
    BatchReceiptOut,
    ConvertToManualOut,
    IngestJobDetail,
    IngestJobList,
    IngestJobOut,
    ReceiptDocumentOut,
    ReceiptRemovedOut,
    ReceiptUploadOut,
    RowBoxesOut,
    RowBoxOut,
    StageResultOut,
    UploadBatchCreate,
    UploadBatchList,
    UploadBatchOut,
    UploadBatchSummaryOut,
)
from app.services import (
    capture,
    ingest,
    receipt_images,
    removal,
    row_boxes,
    store_proposals,
    upload_batches,
)
from app.services.store_proposals import NewStore

router = APIRouter(tags=["receipts"])

# Read the multipart body in bounded chunks; the service enforces the limit too.
_CHUNK = 1024 * 1024


def _decimal_or_none(value: str | None, name: str) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        number = None
    if number is None or not number.is_finite():
        raise ApiError(422, "validation_error", f"{name} must be a decimal string.")
    return number


async def _read_upload(image: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await image.read(_CHUNK)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise ApiError(413, "payload_too_large", "The receipt image exceeds the size limit.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/receipts", response_model=ReceiptUploadOut, status_code=status.HTTP_201_CREATED)
async def upload_receipt(
    request: Request,
    user: Annotated[AppUser, Depends(scoped_user("receipts:capture"))],
    db: DbSession,
    image: Annotated[UploadFile, File()],
    ocr_text: Annotated[str | None, Form()] = None,
    captured_at: Annotated[datetime | None, Form()] = None,
    lat: Annotated[str | None, Form()] = None,
    lon: Annotated[str | None, Form()] = None,
    batch_id: Annotated[uuid.UUID | None, Form()] = None,
    store_id: Annotated[uuid.UUID | None, Form()] = None,
    store_source: Annotated[Literal["nearby", "person"] | None, Form()] = None,
    new_store_id: Annotated[uuid.UUID | None, Form()] = None,
    new_store_name: Annotated[str | None, Form()] = None,
    accuracy_m: Annotated[str | None, Form()] = None,
) -> JSONResponse:
    from app.core.config import get_settings

    if (store_id is None) != (store_source is None):
        raise ApiError(422, "validation_error", "store_id and store_source must be given together.")
    if new_store_id is not None and store_id is not None:
        raise ApiError(422, "validation_error", "Give store_id or new_store_id, not both.")
    accuracy = _decimal_or_none(accuracy_m, "accuracy_m")
    if new_store_id is None and (new_store_name or accuracy is not None):
        raise ApiError(422, "validation_error", "These fields need new_store_id.")
    if accuracy is not None and (accuracy < 0 or not lat):
        raise ApiError(422, "validation_error", "accuracy_m goes with a position, from 0 up.")

    data = await _read_upload(image, get_settings().receipt_max_bytes)
    # The generic Idempotency dependency hashes request.body(), which the multipart
    # parser has already consumed; hash the parsed parts instead (same semantics).
    parts = (
        ocr_text or "",
        captured_at.isoformat() if captured_at else "",
        lat or "",
        lon or "",
        str(batch_id or ""),
        # Only when sent, so a request without them hashes as it always did.
        *(() if store_id is None else (str(store_id), str(store_source))),
        *(
            ()
            if new_store_id is None
            else ("new_store", str(new_store_id), new_store_name or "", accuracy_m or "")
        ),
    )
    request_hash = hashlib.sha256(
        b"POST\n/receipts\n" + hashlib.sha256(data).digest() + "\n".join(parts).encode()
    ).hexdigest()
    guard = IdempotencyGuard(request.headers.get(HEADER), request_hash, user, db)
    await guard.load()
    if guard.replay is not None:
        return guard.replay
    # A store this server doesn't have never refuses the receipt (19, 6A.5).
    store = None
    if (
        store_id is not None
        and store_source is not None
        and await capture.is_active_store(db, store_id)
    ):
        store = ingest.StoreHint(store_id, store_source)
    result = await ingest.upload_receipt(
        db,
        user=user,
        data=data,
        ocr_text=ocr_text,
        captured_at=captured_at,
        lat=_decimal_or_none(lat, "lat"),
        lon=_decimal_or_none(lon, "lon"),
        batch_id=batch_id,
        store=store,
        new_store=(
            None if new_store_id is None else NewStore(new_store_id, new_store_name, accuracy)
        ),
    )
    hint = None
    if store_id is not None:
        # A duplicate keeps the store it came with, even one that has closed since.
        held = store is not None and result.document.capture_location_id == store_id
        hint = "kept" if held else "dropped"
    elif new_store_id is not None:
        # Dropped when the server had this file already, from before the store was met.
        held = await store_proposals.reported_as(db, result.document, new_store_id)
        hint = "kept" if held else "dropped"
    body = ReceiptUploadOut(
        document=ReceiptDocumentOut.from_model(result.document),
        job=IngestJobOut.model_validate(result.job),
        revived=result.revived,
        batch_id=result.batch_id,
        store_hint=hint,
    ).model_dump(mode="json")
    return await guard.commit(201 if result.created else 200, body)


@router.post("/upload-batches", response_model=UploadBatchOut, status_code=status.HTTP_201_CREATED)
async def create_upload_batch(
    payload: UploadBatchCreate, user: CurrentUser, db: DbSession
) -> UploadBatchOut:
    """Open a batch before sending its files, each with this batch's id (issue 122)."""
    batch = await upload_batches.create_batch(db, user=user, file_count=payload.file_count)
    return UploadBatchOut.model_validate(batch)


@router.get("/upload-batches", response_model=UploadBatchList)
async def list_upload_batches(
    _: CurrentUser,
    db: DbSession,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> UploadBatchList:
    """Recent uploads, newest first, each with what its receipts came to."""
    batches, next_cursor = await upload_batches.list_batches(db, cursor=cursor, limit=limit)
    return UploadBatchList(items=[_summary(b) for b in batches], next_cursor=next_cursor)


def _summary(summary: upload_batches.BatchSummary) -> UploadBatchSummaryOut:
    return UploadBatchSummaryOut(
        id=summary.batch.id,
        file_count=summary.batch.file_count,
        created_at=summary.batch.created_at,
        uploaded=len(summary.receipts),
        new=summary.count(outcome="new"),
        revived=summary.count(outcome="revived"),
        already_seen=summary.count(outcome="already_seen"),
        reading=summary.reading,
        adds_up=summary.count(trust="adds_up"),
        check_lines=summary.count(trust="check_lines"),
        couldnt_read=summary.count(trust="couldnt_read"),
        receipts=[
            BatchReceiptOut(
                job=IngestJobOut.model_validate(r.job),
                outcome=r.outcome,
                store=r.store,
                hinted_store=r.hinted_store,
                captured_at=r.captured_at,
                total=r.total,
                item_lines=r.item_lines,
                lines_total=r.lines_total,
                trust=r.trust,
                gap=r.gap,
                held=r.held,
            )
            for r in summary.receipts
        ],
    )


@router.get("/receipts/{document_id}", response_model=ReceiptDocumentOut)
async def get_receipt(document_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ReceiptDocumentOut:
    return ReceiptDocumentOut.from_model(await ingest.get_document(db, document_id))


@router.get("/purchases/{purchase_id}/row-boxes", response_model=RowBoxesOut)
async def get_row_boxes(purchase_id: uuid.UUID, _: CurrentUser, db: DbSession) -> RowBoxesOut:
    """Where each line's printed row sits on the receipt photo (04, 2S; issue 380).

    Found by a local Tesseract pass after reading. A line whose row was not
    found, or not matched with confidence, is left out; so is every line until
    the pass has run.
    """
    found = await row_boxes.boxes_for_purchase(db, purchase_id)
    return RowBoxesOut(
        width=found.width,
        height=found.height,
        lines=[
            RowBoxOut(line_id=b.line_id, left=b.left, top=b.top, width=b.width, height=b.height)
            for b in found.lines
        ],
    )


_IMAGE_HEADERS = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}


@router.get(
    "/receipts/{document_id}/image",
    response_class=Response,
    response_model=None,
    responses={
        200: {
            "description": "The receipt as a browser can show it: the stored original, "
            "or a rendering of it: page 1 of a PDF as PNG, anything else as JPEG "
            "(always a rendering when `width` is given).",
            "content": {"image/png": {}, "image/jpeg": {}, "image/webp": {}},
        },
        404: {"description": "No such receipt, or its stored file is missing."},
        422: {"description": "The stored receipt could not be rendered (`image_unreadable`)."},
    },
)
async def get_receipt_image(
    document_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    width: Annotated[
        int | None, Query(ge=receipt_images.THUMB_MIN, le=receipt_images.THUMB_MAX)
    ] = None,
) -> FileResponse | Response:
    """The receipt as a browser can show it: the original, or a rendering (#30).

    `width` asks for an image no wider than that, for a thumbnail in a list (#28):
    PNG for a PDF page, JPEG for a photograph.
    """
    document = await ingest.get_document(db, document_id)
    job = await ingest.job_for_document(db, document.id)
    if job is not None and job.status == "discarded":
        # Removed: its photo is deleted, and if the delete failed it is still
        # not shown (#74).
        raise ApiError(404, "image_missing", "The stored image is missing.")
    path = document_path(document)
    if not path.is_file():
        raise ApiError(404, "image_missing", "The stored image is missing.")
    shown = await receipt_images.displayable(path, document.mime, width)
    if shown.path is not None:
        return FileResponse(shown.path, media_type=shown.media_type, headers=_IMAGE_HEADERS)
    return Response(content=shown.content, media_type=shown.media_type, headers=_IMAGE_HEADERS)


@router.get("/ingest-jobs", response_model=IngestJobList)
async def list_ingest_jobs(
    _: CurrentUser,
    db: DbSession,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    stage: Annotated[str | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> IngestJobList:
    cursor_id = None
    if cursor:
        try:
            cursor_id = uuid.UUID(cursor)
        except ValueError:
            raise ApiError(422, "validation_error", "Invalid cursor.") from None
    jobs, next_cursor = await ingest.list_jobs(
        db, status=status_filter, stage=stage, cursor=cursor_id, limit=limit
    )
    return IngestJobList(
        items=[IngestJobOut.model_validate(j) for j in jobs],
        next_cursor=None if next_cursor is None else str(next_cursor),
    )


@router.get("/ingest-jobs/{job_id}", response_model=IngestJobDetail)
async def get_ingest_job(
    job_id: uuid.UUID,
    _: CurrentUser,
    db: DbSession,
    include_output: Annotated[bool, Query()] = False,
) -> IngestJobDetail:
    job = await ingest.get_job(db, job_id)
    if job.status == "discarded":
        raise ApiError(404, "receipt_removed", "This receipt was removed.")
    results = await ingest.stage_results_for(db, job.id)
    detail = IngestJobDetail.model_validate(job)
    detail.stage_results = [
        StageResultOut(
            id=r.id,
            stage=r.stage,
            adapter=r.adapter,
            adapter_version=r.adapter_version,
            duration_ms=r.duration_ms,
            created_at=r.created_at,
            output=r.output if include_output else None,
        )
        for r in results
    ]
    return detail


@router.post("/ingest-jobs/{job_id}/retry", response_model=IngestJobOut)
async def retry_ingest_job(job_id: uuid.UUID, _: CurrentUser, db: DbSession) -> IngestJobOut:
    return IngestJobOut.model_validate(await ingest.retry_job(db, job_id))


@router.post("/ingest-jobs/{job_id}/remove", response_model=ReceiptRemovedOut)
async def remove_ingest_job(job_id: uuid.UUID, _: CurrentUser, db: DbSession) -> ReceiptRemovedOut:
    """Remove a receipt that couldn't be read, with its draft if it has one (#74)."""
    return ReceiptRemovedOut(photo_deleted=await removal.remove_failed_job(db, job_id))


@router.post("/ingest-jobs/{job_id}/to-manual", response_model=ConvertToManualOut)
async def convert_ingest_job_to_manual(
    job_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ConvertToManualOut:
    job, purchase = await ingest.convert_to_manual(db, job_id, user)
    return ConvertToManualOut(job=IngestJobOut.model_validate(job), purchase_id=purchase.id)
