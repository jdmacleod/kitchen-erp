"""What a person said is at home (21, 5A): one row a tap, by kitchen."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKey


class AtHomeMark(UUIDPrimaryKey, Base):
    __tablename__ = "at_home_mark"
    __table_args__ = (
        CheckConstraint("said IN ('have', 'out')", name="ck_at_home_mark_said"),
        Index("ix_at_home_mark_kitchen_ingredient", "home_base_id", "ingredient_id", "said_at"),
    )

    home_base_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("home_base.id", ondelete="CASCADE"), nullable=False
    )
    ingredient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ingredient.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    said: Mapped[str] = mapped_column(String(8), nullable=False)
    said_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    said_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
