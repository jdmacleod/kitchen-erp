"""The trial of receipts that file themselves (22, 2Z)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

Condition = Literal["store", "date", "total", "flags", "twin"]


class FilingTrialWrong(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    purchase_id: uuid.UUID
    differed: list[Literal["store", "date", "total"]]
    decided_at: datetime


class FilingTrialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target: int
    in_a_row: int
    checked: int
    met: int
    waiting: int
    amounts_changed: int
    phone_only: int
    wrong: list[FilingTrialWrong]
    missed: dict[Condition, int]
