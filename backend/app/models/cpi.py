"""The Consumer Price Index as BLS published it (20, 2Y-2). Both tables can be fetched again."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, Numeric, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CpiValue(Base):
    """One month of one series. A month BLS didn't publish has no row."""

    __tablename__ = "cpi_value"
    __table_args__ = (CheckConstraint("value > 0", name="ck_cpi_value_positive"),)

    series_id: Mapped[str] = mapped_column(Text, primary_key=True)
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CpiFetch(Base):
    """When BLS was last asked, whatever came of it: one row, so a day has one request."""

    __tablename__ = "cpi_fetch"
    __table_args__ = (CheckConstraint("id = 1", name="ck_cpi_fetch_one_row"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
