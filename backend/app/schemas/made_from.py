"""What an ingredient is made from (07, 3D; #524)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import Field

from app.schemas.base import ApiModel, DecimalStr


class MadeFromOut(ApiModel):
    """One of ``ingredient_name`` gives ``qty`` ``unit`` of the ingredient carrying this."""

    ingredient_id: uuid.UUID
    ingredient_name: str
    qty: DecimalStr
    unit: str
    confirmed: bool


class MadeFromIn(ApiModel):
    ingredient_id: uuid.UUID
    qty: Decimal = Field(gt=0, max_digits=12, decimal_places=4)
    unit: str = Field(min_length=1, max_length=16)
    # An estimate until a person says otherwise: it counts in the unconfirmed share.
    confirmed: bool = False
