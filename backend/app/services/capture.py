"""The server's side of the receipt capture app (docs/spec/19, 6A)."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import ApiToken, AppUser
from app.models.geo import Vendor, VendorLocation
from app.schemas.capture import phone_address
from app.services import identity

# Keys the answers about tokens that are not live. Made once per process, so that
# asking twice about the same one gets the same answer, as a live one would.
_DECOY_KEY = secrets.token_bytes(32)


async def stores(db: AsyncSession) -> list[VendorLocation]:
    """Every active location of an active vendor, in an order that never varies."""
    found = await db.execute(
        select(VendorLocation)
        .join(Vendor, Vendor.id == VendorLocation.vendor_id)
        .where(VendorLocation.active.is_(True), Vendor.active.is_(True))
        .order_by(Vendor.name, VendorLocation.name, VendorLocation.id)
    )
    return list(found.scalars().unique())


async def is_active_store(db: AsyncSession, location_id: uuid.UUID) -> bool:
    found = await db.execute(
        select(VendorLocation.id)
        .join(Vendor, Vendor.id == VendorLocation.vendor_id)
        .where(
            VendorLocation.id == location_id,
            VendorLocation.active.is_(True),
            Vendor.active.is_(True),
        )
    )
    return found.first() is not None


def etag_for(body: bytes) -> str:
    return f'"{hashlib.sha256(body).hexdigest()}"'


def etag_matches(header: str | None, etag: str) -> bool:
    """Whether an If-None-Match header names this ETag, weakly compared."""
    if header is None:
        return False
    named = [tag.strip().removeprefix("W/") for tag in header.split(",")]
    return "*" in named or etag in named


async def prove(db: AsyncSession, token_id: uuid.UUID, nonce: str) -> str:
    """Shows a phone that this server knows its token, before the phone sends it.

    An unknown or revoked id gets an answer that looks the same and does not
    verify, so nobody can learn here which ids exist.
    """
    row = (
        await db.execute(
            select(ApiToken.token_hash)
            .join(AppUser, AppUser.id == ApiToken.user_id)
            .where(ApiToken.id == token_id, ApiToken.revoked_at.is_(None), AppUser.active.is_(True))
        )
    ).scalar_one_or_none()
    decoy = hmac.new(_DECOY_KEY, token_id.bytes, hashlib.sha256).hexdigest()
    return hmac.new((row or decoy).encode(), nonce.encode(), hashlib.sha256).hexdigest()


def known_addresses() -> list[str]:
    """Where phones can find this server, as far as it knows. A mistake in
    ``SERVER_ADDRESS`` is left out here; typed into the form, it is explained."""
    found = []
    for text in get_settings().server_addresses:
        try:
            found.append(phone_address(text))
        except ValueError:
            continue
    return list(dict.fromkeys(found))


def connection_text(
    address: str, token_id: uuid.UUID, plaintext: str, others: Sequence[str] = ()
) -> str:
    """What the code holds: version 1 of the capture app's connection. ``others`` are
    tried when ``address`` doesn't answer; an app that doesn't know them ignores them."""
    held: dict[str, object] = {
        "v": 1,
        "address": address,
        "token_id": str(token_id),
        "token": plaintext,
    }
    if more := [other for other in others if other != address]:
        held["addresses"] = more
    return json.dumps(held, separators=(",", ":"))


def qr_rows(text: str) -> list[str]:
    """``text`` as a QR code, one string of "0" and "1" per row, without a margin."""
    import zxingcpp

    barcode = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode, ec_level="M")
    image = memoryview(zxingcpp.write_barcode_to_image(barcode, scale=1, add_quiet_zones=False))
    height, width = image.shape
    pixels = bytes(image)
    return [
        "".join("1" if p == 0 else "0" for p in pixels[row * width : (row + 1) * width])
        for row in range(height)
    ]


async def connect_phone(
    db: AsyncSession, user: AppUser, name: str, address: str
) -> tuple[ApiToken, list[str]]:
    """A phone's new token, and the code that carries it there. It sends receipts and
    carries the recipes (21, "The copy")."""
    scopes = [identity.RECIPES_SCOPE, identity.PHONE_SCOPE]
    token, plaintext = await identity.create_api_token(db, user, name, scopes)
    return token, qr_rows(connection_text(address, token.id, plaintext, known_addresses()))
