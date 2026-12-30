"""Tidy the catalog's "a kind of" check (#525): the household has both bourbon and
whiskey, and nothing says one is a kind of the other.

Only the pairs the standard list names (``StandardEntry.parent``), which are reviewed:
names alone would make almond butter a kind of butter. Each is a ``guess``, accepted
one at a time, since it changes what recipes naming the parent cost. A pair that
can't be linked (another parent, kinds of its own, another unit) isn't offered.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import standard
from app.models import Ingredient
from app.services import catalog, ingredient_made_by, ingredient_parent
from app.services.cleanup_suggestion import Suggestion, suggestion_key


def missing_parents(rows: Sequence[Ingredient]) -> list[Suggestion]:
    """The links to offer among the active ingredients, read once by Tidy the catalog."""
    by_slug = {i.slug: i for i in rows}
    have_kinds = {i.parent_id for i in rows}
    out = []
    for kind in rows:
        entry = standard.entry(kind.slug)
        parent = by_slug.get(entry.parent) if entry is not None and entry.parent else None
        if (
            parent is None
            or kind.parent_id is not None
            or kind.id in have_kinds
            or parent.parent_id is not None
            or parent.canonical_unit != kind.canonical_unit
        ):
            continue
        out.append(
            Suggestion(
                suggestion_key("ingredient_parent", kind.id, str(parent.id)),
                "ingredient_parent",
                kind.id,
                kind.name,
                "not linked",
                f"a kind of {parent.name}",
                f"recipes that say {parent.name} can then use a {kind.name} price "
                f"when {parent.name} has none",
                str(parent.id),
                other_id=parent.id,
                confidence="guess",
            )
        )
    return out


async def apply(db: AsyncSession, s: Suggestion) -> dict[str, int]:
    """Link the pair and recompute; commits. Returns the result's counts: the link is
    saved first, so recipes that then fail to recompute are counted, not hidden."""
    ingredient = await catalog.get_ingredient(db, s.subject_id)
    before = await ingredient_parent.set_parent(db, ingredient, uuid.UUID(s.value))
    done = await ingredient_made_by.after_link(db, ingredient, also=before)
    return {
        "recipes_recomputed": done.recomputed or 0,
        "recipes_failed": done.recompute_failed or 0,
    }
