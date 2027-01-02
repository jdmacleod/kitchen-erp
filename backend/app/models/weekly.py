"""The weekly review's questions (22, UI-11)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, UUIDPrimaryKey


class WeeklyQuestion(UUIDPrimaryKey, Timestamped, Base):
    """One question chosen for one week. Whether it is still open is read from its own
    page's tables, never from here."""

    __tablename__ = "weekly_question"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('identify', 'proposal', 'pack', 'recipe_name')",
            name="ck_weekly_question_kind",
        ),
        UniqueConstraint("week", "kind", "subject", name="uq_weekly_question_subject"),
    )

    week: Mapped[date] = mapped_column(Date, nullable=False)  # its Monday
    asked_on: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Found answered when a later week was chosen: asked anew, its eight weeks start again.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
