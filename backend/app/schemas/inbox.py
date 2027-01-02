from __future__ import annotations

from datetime import datetime
from typing import Literal

from app.schemas.base import ApiModel, DecimalStr

InboxKind = Literal[
    "receipt",
    "receipt_held",
    "receipt_failed",
    "identify",
    "bridge",
    "vendor_suggestions",
    "link",
    "usda",
    "unconfirmed_bridges",
    "new_product",
    "product_update",
    "reread",
    "older_rules",
    "duplicates",
    "ingredient_duplicates",
    "catalog_cleanup",
    "posted_prices",
    "recipe",
    "flyer_offers",
    "flyer_sources",
    "backups",
]


class InboxItem(ApiModel):
    kind: InboxKind
    title: str
    detail: str
    action_label: str
    action_route: str
    created_at: datetime
    # A failed read's ingest error code, so the client can show the sentence it
    # already keeps for that code (frontend lib/ingestErrors.ts) instead of a copy.
    error_code: str | None = None
    # A receipt row's reading, for its badge: adds_up / check_lines, and with
    # check_lines how far its lines are from the printed total (issue 122).
    trust: Literal["adds_up", "check_lines", "couldnt_read"] | None = None
    gap: DecimalStr | None = None


class InboxReading(ApiModel):
    """What is still being read: shown as a line above the inbox, not as items.

    ``count`` is receipts; ``photos`` and ``pages`` are product captures being
    identified (2L). ``oldest_at`` and ``stalled`` cover all of them.
    """

    count: int
    photos: int = 0
    pages: int = 0
    oldest_at: datetime | None = None
    # Barcodes and pages waiting on the products helper, only once overdue (PD7).
    lookups_overdue: int = 0
    lookups_since: datetime | None = None
    # True once the oldest has been in flight longer than INGEST_STALL_MINUTES, so a
    # stopped worker is not mistaken for a busy one (D21).
    stalled: bool = False
    # Receipts in the batches being read, and how many of them are done: "Reading
    # 4 of 12" (issue 122). Null when nothing is being read.
    batch_done: int | None = None
    batch_of: int | None = None
    # Whole minutes at the recent median pace, at least 1; null until any read has
    # finished to go by.
    minutes_left: int | None = None


class InboxQuestions(ApiModel):
    """This week's questions (22, UI-11): how many are left, and how many more could be
    asked. Home counts these in place of the queues they are drawn from."""

    left: int
    more: int


class InboxOut(ApiModel):
    items: list[InboxItem]
    reading: InboxReading
    questions: InboxQuestions
