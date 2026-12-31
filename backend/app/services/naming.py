"""Naming a household's new products in bulk from the to-identify queue (04, 2I; #88).

A first receipt matches nothing, so every line needs a product and usually an
ingredient. The naming pass offers one row per waiting group, prefilled from the
line's wording, and creates only the rows a person confirmed.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import sameness, standard
from app.catalog.identifiers import lookup_keys
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.ingest.errors import IngestError
from app.ingest.llm import LlmClient
from app.models import AppUser, NamingSuggestion, Product
from app.models.catalog import Ingredient
from app.schemas.catalog import IngredientCreate, IngredientMatch, ProductCreate
from app.schemas.purchases import NameProductRow
from app.services import (
    brands,
    catalog,
    identify_queue,
    line_barcodes,
    line_words,
    naming_candidates,
    naming_words,
    new_products,
    product_same,
)
from app.units import UnitParseFailure, parse_unit

log = get_logger(__name__)

# "2KG", "12CT", "1.5L" in one token, or "16" then "OZ" in two.
_JOINED = re.compile(r"(\d+(?:\.\d+)?)([A-Z]+)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# Some tills print the barcode joined to the last word ("SEEDS-5012345678900")
# and the count bought as "1 PC /PC" after it: neither is part of a name or a size.
_JOINED_CODE = re.compile(r"(.*?)-?\d{8,14}")


@dataclass(frozen=True)
class Pack:
    qty: Decimal
    unit: str


def read_pack(words: list[str]) -> tuple[Pack | None, list[str]]:
    """The first pack size printed in the words, and the words without it.

    Only a size the unit table knows counts: "6RL" (rolls) and "5.3Z" stay in the
    name, and no pack is read from them. A bare number ("EGGS 12") is not a size.
    """
    words = _till_codes_removed(words)
    for i, word in enumerate(words):
        joined = _JOINED.fullmatch(word)
        if joined:
            number, unit_text, width = joined.group(1), joined.group(2), 1
        elif _NUMBER.fullmatch(word) and i + 1 < len(words) and words[i + 1].isalpha():
            number, unit_text, width = word, words[i + 1], 2
        else:
            continue
        unit = parse_unit(unit_text.lower())
        if isinstance(unit, UnitParseFailure):
            continue
        try:
            qty = Decimal(number)
        except InvalidOperation:
            continue
        if qty <= 0:
            continue
        return Pack(qty, unit), words[:i] + words[i + width :]
    return None, words


def _till_codes_removed(words: list[str]) -> list[str]:
    out: list[str] = []
    for printed in words:
        code = _JOINED_CODE.fullmatch(printed)
        word = code.group(1) if code else printed
        if (
            word.startswith("/")
            and len(out) >= 2
            and out[-1] == word[1:]
            and _NUMBER.fullmatch(out[-2])
        ):
            del out[-2:]  # "2 PC /PC": the count bought, then the per-piece mark
            continue
        if word:
            out.append(word)
    return out


def name_from_words(words: list[str]) -> str:
    """Sentence case: "RVRBND BREAD FLR" → "Rvrbnd bread flr"."""
    text = " ".join(words).lower()
    return text[:1].upper() + text[1:]


async def naming_rows(db: AsyncSession, groups: list[dict] | None = None) -> list[dict]:
    """One row per waiting group, in the queue's order, with a suggested name,
    ingredient and pack, and the model's suggestion when one was asked for. The
    one-at-a-time list passes the groups it already loaded."""
    # One load of every name and spelling serves all the groups (#183).
    index = await catalog.ingredient_index(db)
    asked = await _model_suggestions(db, index)
    known = await naming_words.load(db)
    rows: list[dict] = []
    if groups is None:
        groups = await identify_queue.to_identify(db)
    barcodes = await line_barcodes.for_groups(db, groups)
    for group, barcode in zip(groups, barcodes, strict=True):
        norm = group["raw_text_norm"] or ""
        pack, rest = read_pack(norm.split())
        found = await catalog.ingredients_in_text(db, norm, limit=1, index=index) if norm else []
        named = await naming_words.suggest(db, known, group["vendor_id"], rest)
        rows.append(
            {
                "vendor": {"id": group["vendor_id"], "name": group["vendor_name"]},
                "raw_text_norm": group["raw_text_norm"],
                "line_count": group["line_count"],
                "raw_text": group["lines"][0]["raw_text"] if group["lines"] else None,
                "name": named.name,
                "name_words": named.words,
                "name_changes": [asdict(c) for c in named.changes],
                "brand": named.brand,
                "ingredient": found[0] if found else None,
                "pack_qty": pack.qty if pack else None,
                "pack_unit": pack.unit if pack else None,
                "barcode": barcode,
                "model": asked.get((group["vendor_id"], norm)),
                "latest_at": group["lines"][0]["purchased_at"] if group["lines"] else None,
                # Every field from a sure source: the name's words all read (learned
                # or known), and an ingredient the wording names outright (#389).
                "confident": named.unread == 0
                and all(c.source == "learned" for c in named.changes)
                and bool(found)
                and found[0].exact,
            }
        )
    # Products the suggested ingredient already has, closest to the name first (#386).
    ids = {
        r["ingredient"].id for r in rows if r["ingredient"] and r["ingredient"].kind == "ingredient"
    }
    products = await naming_candidates.by_ingredient(db, ids)
    # Every row's brand family in one query, however many brands the queue holds.
    families = await brands.families_of(db, {r["brand"] for r in rows if r["brand"]})
    for r in rows:
        match = r["ingredient"]
        found = products.get(match.id, []) if match and match.kind == "ingredient" else []
        brand = r["brand"]
        family = families.get(brand or "")
        ranked = naming_candidates.rank(r["name"], found, brand, family)
        r["candidates"] = [naming_candidates.brief(p) for p in ranked]
        # Two rows that pass every check above are still not safe to tick in bulk
        # (#593). Narrowed here rather than above because both need the ranked
        # candidates, which are only known once the products are in hand.
        if r["confident"] and (
            # The name says no more than the ingredient it matched: "Milk" could
            # be any of several products under milk, so a tick picks one of them
            # on the person's behalf.
            _says_no_more(r["name"], match)
            # The ingredient already stocks this brand: which of those products
            # the line means is the question being asked, not a settled answer.
            or any(naming_candidates.same_brand(p, brand, family) for p in ranked)
        ):
            r["confident"] = False
    return rows


def _key(text: str) -> str:
    """Letters and digits only, folded: for telling one name from another."""
    return "".join(c for c in text.casefold() if c.isalnum())


def _says_no_more(name: str, match: IngredientMatch | None) -> bool:
    """Whether the suggested name adds nothing to the ingredient it matched.

    A generic food word on its own, which is what "Milk" is: the row names the
    ingredient and no particular product of it.
    """
    if match is None:
        return False
    key = _key(name)
    return key == _key(match.name) or (
        match.matched_spelling is not None and key == _key(match.matched_spelling)
    )


# --- the model's suggestions (N2, N3) ------------------------------------------------


def _suggested_ingredient(
    index: catalog.IngredientIndex, suggestion: NamingSuggestion
) -> IngredientMatch | None:
    if suggestion.ingredient_id is not None:
        ingredient = index.by_id.get(suggestion.ingredient_id)
        if ingredient is None or not ingredient.active:
            return None
        return _match(ingredient)
    if suggestion.standard_key is not None:
        entry = standard.by_key().get(suggestion.standard_key)
        if entry is None:
            return None
        # Created since it was suggested: offer the catalog ingredient instead.
        taken = index.by_slug.get(entry.key)
        if taken is not None:
            return _match(taken)
        return IngredientMatch(
            kind="standard",
            key=entry.key,
            name=entry.name,
            canonical_unit=entry.unit,
            category=entry.category,
            exact=True,
        )
    return None


def _match(ingredient: Ingredient) -> IngredientMatch:
    return IngredientMatch(
        kind="ingredient",
        id=ingredient.id,
        name=ingredient.name,
        canonical_unit=ingredient.canonical_unit,
        active=ingredient.active,
        category=ingredient.category,
        exact=True,
    )


async def _model_suggestions(
    db: AsyncSession, index: catalog.IngredientIndex
) -> dict[tuple[uuid.UUID, str], dict]:
    out: dict[tuple[uuid.UUID, str], dict] = {}
    for s in (await db.execute(select(NamingSuggestion))).scalars():
        out[(s.vendor_id, s.raw_text_norm)] = {
            "status": "asking" if s.status in ("pending", "running") else s.status,
            "name": s.name,
            "ingredient": _suggested_ingredient(index, s) if s.status == "done" else None,
        }
    return out


async def request_suggestions(db: AsyncSession) -> int:
    """Ask the model about every waiting group its wording couldn't name.

    A group already asked about is asked again only if that failed; one waiting
    for its answer, or answered, is left alone. Returns how many were queued.
    """
    queued = 0
    for row in await naming_rows(db):
        model = row["model"]
        if row["ingredient"] is not None or not row["raw_text_norm"]:
            continue
        if model is not None and model["status"] != "failed":
            continue
        stmt = (
            insert(NamingSuggestion)
            .values(
                id=uuid.uuid4(),
                vendor_id=row["vendor"]["id"],
                raw_text_norm=row["raw_text_norm"],
                status="pending",
            )
            .on_conflict_do_update(
                constraint="uq_naming_suggestion_vendor_text",
                set_={
                    "status": "pending",
                    "name": None,
                    "ingredient_id": None,
                    "standard_key": None,
                    "error": None,
                    "locked_at": None,
                    "updated_at": func.now(),
                },
            )
        )
        await db.execute(stmt)
        queued += 1
    await db.commit()
    return queued


async def _claim(db: AsyncSession) -> NamingSuggestion | None:
    now = datetime.now(UTC)
    stale = now - timedelta(seconds=get_settings().ingest_lock_timeout_seconds)
    stmt = (
        select(NamingSuggestion)
        .where(
            or_(
                NamingSuggestion.status == "pending",
                (NamingSuggestion.status == "running") & (NamingSuggestion.locked_at < stale),
            )
        )
        .order_by(NamingSuggestion.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    suggestion = (await db.execute(stmt)).scalar_one_or_none()
    if suggestion is None:
        await db.rollback()
        return None
    suggestion.status = "running"
    suggestion.locked_at = now
    await db.commit()
    return suggestion


async def _known_ingredient(
    db: AsyncSession, ingredient: str | None, product_name: str | None
) -> IngredientMatch | None:
    """The catalog or standard ingredient the model's answer names exactly, or None.

    Its ingredient first, as a whole name or spelling; failing that, one named
    inside its ingredient or product name ("Boneless chicken breast" names chicken
    breast), as for a receipt line's own wording. A near miss is never taken.
    """
    if ingredient:
        for match in await catalog.search_ingredients(
            db, ingredient, include_standard=True, limit=5
        ):
            if match.exact:
                return match
    for text in (ingredient, product_name):
        if text:
            found = await catalog.ingredients_in_text(db, text, limit=1)
            if found:
                return found[0]
    return None


async def run_suggestion_once(db: AsyncSession, *, client: LlmClient | None = None) -> bool:
    """Ask the model about one pending group. Returns False when none was waiting.

    Its answer must validate as ``LineNaming``, and its ingredient counts only when
    it is exactly the name or a spelling of a catalog ingredient or a standard-list
    entry; anything else is dropped (non-negotiable 7). Nothing is created here.
    """
    suggestion = await _claim(db)
    if suggestion is None:
        return False
    try:
        # Imported here: naming_model reads the wording through this module.
        from app.services import naming_model

        answer = await naming_model.ask(db, suggestion, client=client)
    except IngestError as exc:
        suggestion.status, suggestion.error, suggestion.locked_at = "failed", exc.code, None
        await db.commit()
        log.info("naming suggestion failed", extra={"code": exc.code})
        return True
    # Sentence case like the wording's names; the model often answers in lowercase.
    name = answer.product_name
    suggestion.name = name[:1].upper() + name[1:] if name else None
    match = await _known_ingredient(db, answer.ingredient, answer.product_name)
    if match is not None and match.kind == "ingredient":
        suggestion.ingredient_id = match.id
    elif match is not None:
        suggestion.standard_key = match.key
    suggestion.status, suggestion.locked_at = "done", None
    await db.commit()
    return True


async def _existing_ingredient(db: AsyncSession, spec: IngredientCreate) -> uuid.UUID | None:
    """The ingredient a new or standard choice names when one already exists,
    so two rows naming the same new ingredient create it once."""
    if spec.standard_key is not None:
        entry = standard.by_key().get(spec.standard_key)
        if entry is None:
            raise ApiError(422, "unknown_standard_key", "That standard name isn't on the list.")
        found = await db.scalar(select(Ingredient.id).where(Ingredient.slug == entry.key))
        if found is not None:
            return found
        name = entry.name
    else:
        name = spec.name
    return await db.scalar(
        select(Ingredient.id).where(func.lower(Ingredient.name) == name.strip().lower())
    )


def _folded(name: str) -> str:
    return " ".join(name.split()).casefold()


async def _same_product(
    db: AsyncSession, name: str, ingredient_id: uuid.UUID, brand: str | None = None
) -> Product | None:
    """An active product of the ingredient with the same name key (2P): letter case,
    spacing, trademark signs, a printed size and the product's own brand aside."""
    rows = await db.execute(
        select(Product)
        .where(Product.ingredient_id == ingredient_id, Product.active)
        .order_by(Product.created_at, Product.id)
    )
    key = sameness.name_key(name, brand).words
    if not key:
        folded = _folded(name)
        return next((p for p in rows.scalars() if _folded(p.name) == folded), None)
    return next(
        (p for p in rows.scalars() if sameness.name_key(p.name, p.brand).words == key), None
    )


def _brand(text: str | None) -> str | None:
    return (text or "").strip() or None


def _barcode_key(row: NameProductRow) -> str | None:
    """The barcode a row creates its product with, in the form it is stored."""
    if row.product_id is not None or not row.barcode:
        return None
    keys = lookup_keys(row.barcode)
    return keys[0][1] if keys else None


async def name_product(
    db: AsyncSession, user: AppUser, row: NameProductRow
) -> tuple[uuid.UUID, int]:
    """Create one row's product, or use the existing one it names, and apply it to
    every waiting line of its group."""
    queued = await identify_queue.queued_line_ids(db, row.vendor_id, row.raw_text_norm)
    if not queued:
        raise ApiError(409, "already_identified", "These lines have been identified already.")
    if row.product_id is not None:
        product = await db.get(Product, row.product_id)
        if product is None or not product.active:
            raise ApiError(409, "product_unavailable", "That product is no longer active.")
    else:
        ingredient_id = row.ingredient_id
        ingredient = row.ingredient
        if ingredient is not None:
            ingredient_id = await _existing_ingredient(db, ingredient)
            if ingredient_id is not None:
                ingredient = None
        if ingredient_id is not None and not row.allow_duplicate:
            same = await _same_product(db, row.name, ingredient_id, _brand(row.brand))
            if same is not None:
                raise ApiError(
                    409,
                    "product_exists",
                    f"{same.name} already exists with this ingredient.",
                    {"product_id": str(same.id)},
                )
        payload = ProductCreate(
            name=row.name,
            brand=_brand(row.brand),
            ingredient_id=ingredient_id,
            ingredient=ingredient,
            pack_qty=row.pack_qty,
            pack_unit=row.pack_unit,
            barcode=(row.barcode or "").strip() or None,
            allow_duplicate=row.allow_duplicate,
        )
        # The same product under another ingredient is offered too (#348).
        await product_same.refuse_same(db, payload)
        per_weight = await new_products.lines_per_weight(db, queued)
        product = await catalog.create_product(db, payload, per_weight=per_weight)
    applied = await identify_queue.apply_to_identify(
        db,
        user,
        vendor_id=row.vendor_id,
        raw_text_norm=row.raw_text_norm,
        product_id=product.id,
        ignore=False,
        line_ids=None,
    )
    # A suggested expansion the person undid is offered less from now on (#384).
    for undone in row.forget_words:
        await line_words.forget(db, row.vendor_id, undone.word, undone.expansion)
    return product.id, applied


async def name_products(db: AsyncSession, user: AppUser, rows: list[NameProductRow]) -> list[dict]:
    """Each confirmed row on its own: one that fails reports why, and the rest go on."""
    results: list[dict] = []
    # Two groups that print one barcode are one product: the second row uses the product
    # the first just made, instead of failing as ``barcode_taken``.
    made: dict[str, uuid.UUID] = {}
    for given in rows:
        code = _barcode_key(given)
        row = given.model_copy(update={"product_id": made[code]}) if code in made else given
        base = {"vendor_id": row.vendor_id, "raw_text_norm": row.raw_text_norm}
        try:
            product_id, applied = await name_product(db, user, row)
        except ApiError as exc:
            await db.rollback()
            # The rollback expired everything loaded, the signed-in user included,
            # and the next row writes that user's id on the lines it identifies.
            await db.refresh(user)
            error: dict = {"code": exc.code, "message": exc.message}
            if exc.code == "product_exists" and exc.details:
                error["product"] = await catalog.get_product(
                    db, uuid.UUID(exc.details["product_id"])
                )
            results.append({**base, "product_id": None, "applied": 0, "error": error})
            continue
        if code is not None:
            made[code] = product_id
        results.append({**base, "product_id": product_id, "applied": applied, "error": None})
    return results
