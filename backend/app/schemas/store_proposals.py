"""New stores a phone reported, and what a person decides (docs/spec/19, 6D)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.schemas.base import ApiModel, DecimalStr
from app.schemas.geo import Lat, Lon, Name, Phone, VendorKind
from app.services.store_codes import MAX_CODE_LENGTH

# Where a proposed value came from; "phone" is the position it was scanned at.
ProposedSource = Literal["person", "receipt", "map", "osm", "phone", "default"]


class ProposedValue(ApiModel):
    value: str
    source: ProposedSource


class ProposedPin(ApiModel):
    lat: DecimalStr
    lon: DecimalStr
    source: ProposedSource


class StoreRef(ApiModel):
    id: uuid.UUID
    name: str


class KnownLocation(ApiModel):
    id: uuid.UUID
    vendor_name: str
    location_name: str


class ProposalReceipt(ApiModel):
    document_id: uuid.UUID
    purchase_id: uuid.UUID | None
    at: datetime


class StoreProposalOut(ApiModel):
    id: uuid.UUID
    created_at: datetime
    # By field: name, address, phone, store_number, kind, opening_hours, website.
    fields: dict[str, ProposedValue]
    # Null when the phone had no fix: the person places it.
    pin: ProposedPin | None
    # A vendor the household has, of a like name: this may be a new branch of it.
    vendor: StoreRef | None
    # A store of a like name right there: probably this one.
    location: KnownLocation | None
    receipts: list[ProposalReceipt]


class StoreProposalList(ApiModel):
    items: list[StoreProposalOut]


class StoreProposalAccept(ApiModel):
    """The form as the person left it. Either an existing vendor or a new one."""

    vendor_id: uuid.UUID | None = None
    vendor_name: Name | None = None
    kind: VendorKind = "independent"
    website: str | None = Field(default=None, max_length=500)
    location_name: Name
    lat: Lat
    lon: Lon
    address: str | None = Field(default=None, max_length=500)
    phone: Phone | None = None
    opening_hours: str | None = None
    store_number: Annotated[str, Field(max_length=MAX_CODE_LENGTH)] | None = None

    @model_validator(mode="after")
    def _one_vendor(self) -> StoreProposalAccept:
        if (self.vendor_id is None) == (self.vendor_name is None):
            raise ValueError("Provide exactly one of vendor_id or vendor_name.")
        return self


class StoreProposalMatch(ApiModel):
    vendor_location_id: uuid.UUID


class StoreProposalDecided(ApiModel):
    """Where its receipts went."""

    vendor_id: uuid.UUID
    vendor_name: str
    location_id: uuid.UUID
    location_name: str
