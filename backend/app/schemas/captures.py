"""Barcode lookups and product captures (04, 2L)."""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from app.catalog.identifiers import Symbology
from app.schemas.base import ApiModel
from app.schemas.catalog import ProductOut
from app.schemas.geo import Lat, Lon


class BarcodeLookupIn(ApiModel):
    code: Annotated[str, Field(min_length=4, max_length=32)]
    symbology: Symbology | None = None
    vendor_location_id: uuid.UUID | None = None
    lat: Lat | None = None
    lon: Lon | None = None

    @model_validator(mode="after")
    def _pair(self):
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon must be given together")
        return self


class WeighedLabel(ApiModel):
    """What a weighed-item label's digits say: its item code, and its price or weight."""

    item: str
    price: str | None
    weight: str | None


class BarcodeLookupOut(ApiModel):
    result: Literal["product", "label", "proposal", "unknown"]
    product: ProductOut | None = None
    proposal_id: uuid.UUID | None = None
    label: WeighedLabel | None = None
    vendor_location_id: uuid.UUID | None = None
    # A weighed-item label with no store given or nearby: ask "Which store is this label from?"
    needs_store: bool = False


Address = Annotated[str, Field(min_length=8, max_length=2048)]


class CapturedImage(ApiModel):
    """An image the page's own browser could read (best effort, 2M)."""

    url: Annotated[str, Field(max_length=2048)]
    data_base64: str


# Half of a surrogate pair. A storefront that cuts its text short can split an
# emoji, and the browser sends the half as "\\ud83d"; it cannot be stored as UTF-8.
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def _whole(value: Any) -> Any:
    """Every string in the page, with a lone surrogate replaced by U+FFFD."""
    if isinstance(value, str):
        return _LONE_SURROGATE.sub("\ufffd", value)
    if isinstance(value, list):
        return [_whole(v) for v in value]
    if isinstance(value, dict):
        return {_whole(k): _whole(v) for k, v in value.items()}
    return value


class ForLines(ApiModel):
    """A To identify group: one vendor's waiting lines with this wording (04, 2D)."""

    vendor_id: uuid.UUID
    raw_text_norm: Annotated[str, Field(min_length=1, max_length=500)]


class PageCaptureIn(ApiModel):
    """What the bookmarklet collects, or just a pasted address (2M).

    ``dom_text`` and ``structured_data`` are checked for size by the endpoint, so a
    page that is too large gets a 413 naming the field rather than a 422.
    """

    channel: Literal["clip", "paste_url"] = "clip"
    page_url: Address
    canonical_url: Address | None = None
    title: Annotated[str, Field(max_length=500)] | None = None
    meta: dict[str, Annotated[str, Field(max_length=4000)]] = Field(default={}, max_length=300)
    structured_data: list[str] = Field(default=[], max_length=20)
    dom_text: str = ""
    image_urls: list[Annotated[str, Field(max_length=2048)]] = Field(default=[], max_length=12)
    images: list[CapturedImage] = Field(default=[], max_length=4)
    vendor_id: uuid.UUID | None = None
    without_store: bool = False
    # Who makes it: the page is the maker's own, not a store's. Remembered for the site.
    maker: Annotated[str, Field(max_length=120)] | None = None
    # The waiting lines this page was clipped for: accepting it identifies them.
    for_lines: ForLines | None = None
    # Marked lines the person said this page is not for: a page already waiting for
    # them, clipped again, lets them go (#684).
    not_for_lines: ForLines | None = None

    @model_validator(mode="before")
    @classmethod
    def _no_half_characters(cls, data: Any) -> Any:
        return _whole(data)

    @model_validator(mode="after")
    def _one_owner(self):
        if self.maker is not None:
            self.maker = self.maker.strip() or None
            if self.maker is None:
                raise ValueError("maker must not be blank")
            if self.vendor_id is not None or self.without_store:
                raise ValueError("a page is its maker's, a vendor's, or neither")
        return self


class LineCheckIn(ApiModel):
    """The page about to be saved, and the waiting lines it would be for (#684)."""

    page_url: Address
    title: Annotated[str, Field(max_length=500)] | None = None
    meta: dict[str, Annotated[str, Field(max_length=4000)]] = Field(default={}, max_length=300)
    structured_data: list[str] = Field(default=[], max_length=20)
    for_lines: ForLines

    @model_validator(mode="before")
    @classmethod
    def _no_half_characters(cls, data: Any) -> Any:
        return _whole(data)


class LineCheckOut(ApiModel):
    title: str | None
    # False when the page and the line have no word in common.
    shares_word: bool


class AddressIn(ApiModel):
    page_url: Address


class VendorRef(ApiModel):
    id: uuid.UUID
    name: str


class KnownProduct(ApiModel):
    """The catalog product an address already names (2P): "Already in your catalog"."""

    product_id: uuid.UUID
    name: str
    reason: Literal["identifier", "listing"]


class AddressPreviewOut(ApiModel):
    """What an address alone says; nothing is fetched (criterion 88)."""

    vendor: VendorRef | None
    canonical_url: str
    title: str | None
    item_number: str | None
    known: KnownProduct | None = None
    # The maker a person said this site belongs to (#683).
    maker: str | None = None
