"""Product proposals (04, 2L)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field

from app.catalog.attributes import ProductKind
from app.schemas.base import ApiModel, DecimalStr
from app.schemas.catalog import HouseBrandOut, IngredientSummary
from app.schemas.geo import BrandFamilyRef
from app.schemas.product_photos import PhotoRole, PhotoSummary, ProductPhotoOut

ProposalStatus = Literal["pending", "accepted", "rejected", "superseded"]
ProposalKind = Literal["new_product", "product_update"]
CaptureChannel = Literal["clip", "paste_url", "barcode", "photo", "helper"]


class FieldCandidateOut(ApiModel):
    value: Any
    source: str
    confidence: str | None = None
    # "helper" when the products helper brought it (2N): the badge "Lookup helper".
    via: str | None = None


class ProposalFieldOut(FieldCandidateOut):
    """The chosen value and where it came from, with every other candidate (criterion 73)."""

    alternatives: list[FieldCandidateOut] = []  # noqa: RUF012
    conflict: bool = False


class CaptureOut(ApiModel):
    id: uuid.UUID
    channel: CaptureChannel
    source_url: str | None
    captured_at: datetime


class ProductJobOut(ApiModel):
    id: uuid.UUID
    kind: str
    status: str
    last_error: str | None


class LocationChoice(ApiModel):
    id: uuid.UUID
    name: str


class ProposalVendor(ApiModel):
    """The page's vendor, for the meta line and the posted price's store."""

    id: uuid.UUID
    name: str
    price_scope: Literal["chain", "location"]
    locations: list[LocationChoice]
    suggested_location_id: uuid.UUID | None


class ProposalReading(ApiModel):
    """How the capture was identified: a barcode, the vision model, or text and a model."""

    path: Literal["barcode", "vision", "ocr_text", "unread", "page"]
    error: str | None = None


class LookupState(ApiModel):
    status: Literal["open", "answered", "closed"]
    created_at: datetime
    answered_at: datetime | None


class MatchCandidateOut(ApiModel):
    """A fuzzy candidate as review shows it (2P): the product as it is now, and the
    sameness verdict against this proposal. A verdict labels; it never preselects."""

    product_id: uuid.UUID
    name: str
    brand: str | None
    pack_qty: DecimalStr | None
    pack_unit: str | None
    pack_count: int | None = None
    piece_name: str | None = None
    photo: PhotoSummary | None = None
    ingredient: IngredientSummary
    score: DecimalStr
    verdict: Literal["same", "other_size", "variant", "similar"]
    # "X is Y's own brand" when it is another store family's brand (16, 2R-2).
    brand_note: str | None = None
    reasons: list[str]
    # The identifying words only this proposal has, and only the product has.
    only_here: list[str]
    only_there: list[str]


class LookAlikeOut(ApiModel):
    """Another pending proposal the sameness rules call the same product (2P)."""

    id: uuid.UUID
    title: str | None


class ProposalForLines(ApiModel):
    """The waiting receipt lines a proposal was clipped for, and how many still wait."""

    vendor_id: uuid.UUID
    vendor_name: str
    raw_text_norm: str
    waiting: int
    # False when the page and the wording have no word in common: review warns (#684).
    shares_word: bool


class MakerPrice(ApiModel):
    amount: DecimalStr
    qty: DecimalStr
    unit: str


class BoughtAt(ApiModel):
    id: uuid.UUID
    name: str


class ProposalMaker(ApiModel):
    """The maker's own page a proposal was clipped from, and its price for reference."""

    name: str
    url: str
    price: MakerPrice | None
    # The store it is bought at: for a proposal, the one to offer first.
    bought_at: BoughtAt | None = None


class MakerPageOut(ProposalMaker):
    last_captured_at: datetime


class MakerPageList(ApiModel):
    items: list[MakerPageOut]


class PageSize(ApiModel):
    """One size a maker's page lists. A bundle's pack is what each one in it holds."""

    key: str
    name: str
    pack: dict[str, str] | None
    price: MakerPrice | None
    bundle: bool
    # How many the bundle seems to hold, for a person to confirm.
    count: int | None
    # The page's own address names it.
    on_page: bool


class SizeIn(ApiModel):
    """The size bought: its key, or "other" for none of those listed."""

    size: Annotated[str, Field(min_length=1, max_length=64)]
    # How many a bundle holds.
    count: Annotated[int, Field(ge=1, le=999)] | None = None


class ProposalOut(ApiModel):
    id: uuid.UUID
    kind: ProposalKind
    status: ProposalStatus
    product_id: uuid.UUID | None
    capture: CaptureOut | None
    fields: dict[str, ProposalFieldOut]
    # For a pending Product update, the fields that say something its product lacks (#588):
    # review lists these under "What's new", by the rule that opened it.
    whats_new: list[str] | None = None
    match: dict[str, Any]
    # The match's fuzzy candidates, ordered by verdict then similarity (2P).
    candidates: list[MatchCandidateOut] = []  # noqa: RUF012
    # Other pending proposals that are likely the same product (2P).
    look_alikes: list[LookAlikeOut] = []  # noqa: RUF012
    listing: dict[str, Any] | None
    vendor: ProposalVendor | None = None
    maker: ProposalMaker | None = None
    # For a maker's page with several sizes or a bundle: those it lists, and the one chosen.
    sizes: list[PageSize] = []  # noqa: RUF012
    chosen_size: str | None = None
    price: dict[str, Any] | None
    photos: list[ProductPhotoOut]
    jobs: list[ProductJobOut]
    reading: ProposalReading | None = None
    # The latest "Look this up online" request, for its asked / overdue / answered state.
    lookup: LookupState | None = None
    # The store brand the proposed brand names (16, 2R): review starts it as a store brand.
    house_brand: HouseBrandOut | None = None
    # With no house brand, the families whose own-brand barcode prefix the proposed GTIN
    # starts with (2R-3): review offers a store brand for a person to confirm.
    barcode_families: list[BrandFamilyRef] = []  # noqa: RUF012
    decided_at: datetime | None
    result: dict[str, Any] | None
    created_at: datetime
    # The title as a short name (#347): no brand in front, no pack size, sentence
    # case. Review starts the name field with it; None when the title is already short.
    short_title: str | None = None
    # The To identify group it was clipped for (04, 2D): accepting identifies them.
    for_lines: ProposalForLines | None = None


class MatchUndone(ApiModel):
    """How many receipt lines went back to To identify."""

    lines: int


class ClipMatch(ApiModel):
    """Receipt lines that are a product because a page was clipped for them (#684)."""

    proposal_id: uuid.UUID
    vendor_name: str
    raw_text_norm: str
    lines: int


class ClipMatchList(ApiModel):
    items: list[ClipMatch]


class ProposalSummary(ApiModel):
    id: uuid.UUID
    kind: ProposalKind
    status: ProposalStatus
    title: str | None
    brand: str | None
    channel: CaptureChannel | None
    has_conflict: bool
    # Other pending proposals that are likely the same product (2P).
    look_alikes: list[uuid.UUID] = []  # noqa: RUF012
    created_at: datetime


class ProposalList(ApiModel):
    items: list[ProposalSummary]
    counts: dict[str, int]


class ProposalEditIn(ApiModel):
    """A person's values, by field; they win over every other source."""

    edits: dict[str, Any] = Field(min_length=1)


class PriceIn(ApiModel):
    """The reviewer's posted price: what was paid for how much (0.69 for 1 lb)."""

    amount: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=4)]
    qty: Annotated[Decimal, Field(gt=0)] = Decimal("1")
    unit: Annotated[str, Field(min_length=1, max_length=16)] = "each"


class BrandCheckIn(ApiModel):
    """What review would accept: the ingredient, by id or as it will be made, and the
    person's brand, pack and price so far."""

    ingredient_id: uuid.UUID | None = None
    ingredient_name: Annotated[str, Field(max_length=200)] | None = None
    ingredient_category: Annotated[str, Field(max_length=100)] | None = None
    edits: dict[str, Any] = {}  # noqa: RUF012
    price: PriceIn | None = None


class BrandCheckOut(ApiModel):
    """Why accepting would drop the brand, or null when it is kept, and the kind a new
    product then starts with."""

    dropped: Literal["not_a_brand", "store_name", "loose"] | None
    kind: ProductKind


class AcceptIn(ApiModel):
    action: Literal["new", "update"]
    product_id: uuid.UUID | None = None
    ingredient_id: uuid.UUID | None = None
    kind: ProductKind | None = None
    # Keep the brand on produce even where it would be dropped (see BrandCheckOut).
    keep_brand: bool = False
    edits: dict[str, Any] = {}  # noqa: RUF012
    record_price: bool = False
    # Overrides the page's price and what it is for; it also settles a price conflict.
    price: PriceIn | None = None
    vendor_location_id: uuid.UUID | None = None
    main_photo_id: uuid.UUID | None = None
    photo_roles: dict[uuid.UUID, PhotoRole] = {}  # noqa: RUF012
    hidden_photo_ids: list[uuid.UUID] = []  # noqa: RUF012
    # For a maker's page: the store the product is bought at, if the person says (#683).
    bought_at_vendor_id: uuid.UUID | None = None
    # False leaves the waiting lines it was clipped for in To identify (#684).
    match_lines: bool = True
