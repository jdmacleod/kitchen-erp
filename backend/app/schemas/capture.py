"""What the receipt capture app reads and says (docs/spec/19, 6A)."""

from __future__ import annotations

import ipaddress
import uuid
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from app.schemas.base import ApiModel, DecimalStr
from app.schemas.identity import ApiTokenOut


class CaptureStoreOut(ApiModel):
    """One store a receipt can be filed under, and nothing else about it."""

    id: uuid.UUID
    vendor_name: str
    location_name: str
    lat: DecimalStr
    lon: DecimalStr
    # A stall's market, so the phone can tell the two apart.
    parent_location_id: uuid.UUID | None


class CaptureDecidedStore(ApiModel):
    """What became of a store this user's phone reported as new (6D)."""

    # The id the phone made for it.
    new_store_id: uuid.UUID
    outcome: Literal["accepted", "matched", "dismissed"]
    # Null when it was dismissed.
    vendor_location_id: uuid.UUID | None


class CaptureStoreList(ApiModel):
    items: list[CaptureStoreOut]
    decided: list[CaptureDecidedStore]
    # Where else the phone can look for this server, should its address change.
    addresses: list[str]


class CaptureHelloIn(ApiModel):
    token_id: uuid.UUID
    # Random and new each time, so an old answer proves nothing.
    nonce: str = Field(min_length=16, max_length=128)


class CaptureHelloOut(ApiModel):
    """``proof`` is HMAC-SHA256 of the nonce, in lower-case hex. Its key is the
    token's SHA-256, also as lower-case hex text, which the phone can work out."""

    proof: str


def _only_this_computer(host: str) -> bool:
    """Whether a phone told this address would look for the server on itself."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")
    return ip.is_loopback or ip.is_unspecified


def phone_address(text: str) -> str:
    """A server's address as a phone can use it: a scheme, a host and perhaps a port."""
    text = text.strip().rstrip("/")
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ValueError("That isn't an address.") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("The address starts with http:// or https://.")
    if port == 0 or text != f"{parts.scheme}://{parts.netloc}" or "@" in parts.netloc:
        raise ValueError("The address is only the server's name and port.")
    if _only_this_computer(parts.hostname):
        raise ValueError("A phone can't reach this address. Use the one on your home network.")
    return text


class CapturePhoneIn(ApiModel):
    name: str = Field(min_length=1, max_length=200)
    # Where the phone finds this server: a scheme, a host and perhaps a port.
    address: str = Field(min_length=1, max_length=300)

    @field_validator("address")
    @classmethod
    def _origin(cls, value: str) -> str:
        return phone_address(value)


class CapturePhoneOut(ApiModel):
    """A new phone's token, drawn as a QR code. Given once and never kept."""

    token: ApiTokenOut
    address: str
    # One string per row of the code, "1" for a dark square; no margin.
    code: list[str]
