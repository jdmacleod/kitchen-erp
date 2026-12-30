"""What an ingredient is a kind of (07, 3D; #525)."""

from __future__ import annotations

import uuid

from app.schemas.base import ApiModel


class RelatedIngredient(ApiModel):
    id: uuid.UUID
    name: str


class ParentIn(ApiModel):
    parent_id: uuid.UUID
