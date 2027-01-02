"""Makers' own sites and pages (04, 2M; #683)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, UUIDPrimaryKey


class MakerSite(UUIDPrimaryKey, Timestamped, Base):
    """A site a person said is a maker's own: its pages are not a store's."""

    __tablename__ = "maker_site"
    __table_args__ = (UniqueConstraint("host", name="uq_maker_site_host"),)

    host: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class MakerPage(UUIDPrimaryKey, Timestamped, Base):
    """A product's page on its maker's site. The price is for reference: it is never an
    observation, and no comparison, recipe cost or trip plan reads this table."""

    __tablename__ = "maker_page"
    __table_args__ = (
        UniqueConstraint("canonical_url", name="uq_maker_page_url"),
        CheckConstraint(
            "(price_amount IS NULL) = (price_qty IS NULL) "
            "AND (price_amount IS NULL) = (price_unit IS NULL)",
            name="ck_maker_page_price",
        ),
    )

    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    maker_name: Mapped[str] = mapped_column(Text, nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    price_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    price_qty: Mapped[Decimal | None] = mapped_column(Numeric)
    price_unit: Mapped[str | None] = mapped_column(String(16), ForeignKey("unit.code"))
    # The store a person said they buy it at. It is a link only, never a price.
    bought_at_vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vendor.id", ondelete="SET NULL")
    )
    last_captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
