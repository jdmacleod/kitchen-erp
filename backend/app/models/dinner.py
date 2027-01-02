"""Recipes picked for dinner, and when one was cooked (22, 5B)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKey


class RecipeCooked(UUIDPrimaryKey, Base):
    """A recipe cooked in a kitchen on a day, once however often it is said."""

    __tablename__ = "recipe_cooked"
    __table_args__ = (
        UniqueConstraint("recipe_id", "home_base_id", "cooked_on", name="uq_recipe_cooked_day"),
    )

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False
    )
    home_base_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("home_base.id", ondelete="CASCADE"), nullable=False
    )
    cooked_on: Mapped[date] = mapped_column(Date, nullable=False)
    cooked_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DinnerPick(UUIDPrimaryKey, Base):
    """A recipe someone picked. One is open at a time for a recipe and kitchen."""

    __tablename__ = "dinner_pick"
    __table_args__ = (
        Index(
            "uq_dinner_pick_open",
            "home_base_id",
            "recipe_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    home_base_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("home_base.id", ondelete="CASCADE"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False, index=True
    )
    picked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    picked_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when cooking it ended it, so that Undo brings it back.
    cooked_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recipe_cooked.id", ondelete="SET NULL")
    )
