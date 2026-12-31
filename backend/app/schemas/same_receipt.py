"""Purchases that may be the same receipt read twice (04, 2H; #602)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from app.schemas.base import ApiModel


class SameReceipt(ApiModel):
    id: uuid.UUID
    purchased_at: datetime
    status: Literal["draft", "reviewed", "committed"]
    source: Literal["receipt", "manual", "import"]


class SameReceiptList(ApiModel):
    items: list[SameReceipt]


class NotTheSame(ApiModel):
    other_id: uuid.UUID
