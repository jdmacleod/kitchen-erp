"""Request and response models for receipt upload and ingest jobs (Phase 2C)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.base import ApiModel, DecimalStr


class ReceiptDocumentOut(ApiModel):
    id: uuid.UUID
    sha256: str
    mime: str
    bytes: int
    captured_at: datetime | None
    has_capture_geo: bool
    has_client_ocr_text: bool
    uploaded_by: uuid.UUID
    created_at: datetime

    @classmethod
    def from_model(cls, document: Any) -> ReceiptDocumentOut:
        return cls(
            id=document.id,
            sha256=document.sha256,
            mime=document.mime,
            bytes=document.bytes,
            captured_at=document.captured_at,
            has_capture_geo=document.capture_geo is not None,
            has_client_ocr_text=document.client_ocr_text is not None,
            uploaded_by=document.uploaded_by,
            created_at=document.created_at,
        )


class IngestJobOut(ApiModel):
    id: uuid.UUID
    receipt_document_id: uuid.UUID
    stage: str
    status: str
    attempts: int
    last_error: str | None
    last_error_detail: str | None = None
    next_attempt_at: datetime | None
    locked_at: datetime | None
    purchase_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    # When it was last sent to be read: a receipt removed and uploaded again
    # shows that day, not its first upload (issue 122).
    uploaded_at: datetime


class StageResultOut(ApiModel):
    id: uuid.UUID
    stage: str
    adapter: str
    adapter_version: str
    duration_ms: int
    created_at: datetime
    output: dict[str, Any] | None = None


class IngestJobDetail(IngestJobOut):
    stage_results: list[StageResultOut] = Field(default_factory=list)


class IngestJobList(ApiModel):
    items: list[IngestJobOut]
    next_cursor: str | None = None


class ReceiptUploadOut(ApiModel):
    document: ReceiptDocumentOut
    job: IngestJobOut
    # This receipt was removed before and is being read again (#74).
    revived: bool = False
    # The upload batch it was counted in (issue 122).
    batch_id: uuid.UUID
    # What became of the store sent with it (19, 6A): "dropped" when the store is
    # unknown or no longer active, or when the receipt was already here without it.
    store_hint: Literal["kept", "dropped"] | None = None


class UploadBatchCreate(ApiModel):
    # How many files the person chose, before any is sent.
    file_count: int = Field(ge=1, le=500)


class UploadBatchOut(ApiModel):
    id: uuid.UUID
    file_count: int
    created_at: datetime


class BatchReceiptOut(ApiModel):
    """One file in a batch, with what its reading came to once read."""

    job: IngestJobOut
    outcome: Literal["new", "revived", "already_seen"]
    store: str | None = None
    # Until it is read: the store the phone filed it under, and when it was scanned
    # (19, 6A), which tell waiting receipts apart.
    hinted_store: str | None = None
    captured_at: datetime | None = None
    # Once read: when the purchase was made, as the receipt prints it.
    purchased_at: datetime | None = None
    total: DecimalStr | None = None
    item_lines: int | None = None
    lines_total: DecimalStr | None = None
    # Null while it is being read, or when it was entered by hand instead.
    trust: Literal["adds_up", "check_lines", "couldnt_read"] | None = None
    # With check_lines: how far the lines are from the printed total.
    gap: DecimalStr | None = None
    held: bool = False


class UploadBatchSummaryOut(UploadBatchOut):
    """A batch with its counts: what was uploaded, and what the readings came to."""

    uploaded: int
    new: int
    revived: int
    already_seen: int
    reading: int
    adds_up: int
    check_lines: int
    couldnt_read: int
    receipts: list[BatchReceiptOut]


class UploadBatchList(ApiModel):
    items: list[UploadBatchSummaryOut]
    next_cursor: str | None = None


class ReceiptRemovedOut(ApiModel):
    photo_deleted: bool


class ConvertToManualOut(ApiModel):
    job: IngestJobOut
    purchase_id: uuid.UUID


class RowBoxOut(ApiModel):
    """Where a line's printed row sits on the receipt photo, in the photo's pixels."""

    line_id: uuid.UUID
    left: int
    top: int
    width: int
    height: int


class RowBoxesOut(ApiModel):
    """The rows found on the receipt photo (04, 2S). ``width`` and ``height`` are
    the upright photo's size the boxes are measured in; both are null, and
    ``lines`` empty, when no boxes have been found."""

    width: int | None = None
    height: int | None = None
    lines: list[RowBoxOut] = Field(default_factory=list)
