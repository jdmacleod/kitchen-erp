from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from app.schemas.base import ApiModel


class WeeklyQuestionOut(ApiModel):
    """One question to answer, as its own page knows it."""

    id: uuid.UUID
    kind: Literal["identify", "proposal", "pack", "recipe_name"]
    # The vendor id, a space and the wording; the proposal's id; the product's id; or the
    # recipe name as normalized.
    subject: str
    title: str
    where: str | None
    why: str | None


class WeeklyReviewOut(ApiModel):
    week: date
    items: list[WeeklyQuestionOut]
    # How many more "Ten more" could add, and how many have faded to their own pages.
    more: int
    older: int
