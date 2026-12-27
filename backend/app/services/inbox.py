"""The unified inbox: everything the system could not finish on its own.

One list, computed from existing tables; there is no inbox table. Receipts come
first, then products and prices, then the catalog's backlog, oldest first within
each (``_GROUP``).
Spec: docs/spec/09-information-architecture.md, "Unified inbox".

    kind             source                                         one row per
    ---------------  ---------------------------------------------  -----------------
    receipt          draft or reviewed purchases, excluding those   purchase
                     whose ingest job is still reading or failed
    receipt_held     a receipt draft far off its printed total      purchase
                     (purchases.assess, #121); in place of its
                     receipt row
    receipt_failed   failed ingest jobs                             job
    identify         identify_queue.to_identify (unmatched)         one aggregate row
    bridge           pricebook.needs_bridge (failed normalization)  one aggregate row
    vendor_suggest.. vendor_suggestion awaiting a decision (1F)     one aggregate row
    link             ingredients still unreviewed against the       one aggregate row
                     standard list (1G)
    usda             usda_review.review_list, when linking is done  one aggregate row
                     or a linked ingredient has suggestions (1G)
    unconfirmed_bri. unconfirmed_bridges.waiting: densities and     one aggregate row
                     measures nobody has checked (issue 356)
    new_product      pending new-product proposals (2L)             one aggregate row
    product_update   pending product-update proposals (2N)          one aggregate row
    reread           re-read proposals ready with changes (04, 2S)  one aggregate row
    older_rules      drafts read with older line rules (issue 382) one aggregate row
    posted_prices    refreshed posted prices awaiting a person (2N) one aggregate row
    recipe           recipe_resolution.queue_counts: recipe names    one aggregate row
                     that resolve to no ingredient (07, 3C)
    flyer_offers     watched flyer offers to match (18, F13)         one aggregate row
    flyer_sources    a circular whose ad week went unread (18, U8)  source
    backups          the backup check degraded for a reason other    one row
                     than "not set up" (Part 1, d7)

Receipts (and receipts being read again, 2S), product photos and product pages
still being read are not items: they come back as ``reading`` so Home can show
one line above the list.

The identify and bridge kinds reuse the queries behind their own pages rather
than restating them, so the inbox can never count something those pages do not
show. Any kind failing fails the whole request: a partial inbox that looks
complete would say "nothing needs you" when that is not known (D6).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import LineReread
from app.models.catalog import Ingredient
from app.schemas.inbox import InboxItem, InboxOut, InboxReading
from app.services import (
    catalog_cleanup,
    flyer_inbox,
    identify_queue,
    ingredient_duplicates,
    lookups,
    posted_price_changes,
    pricebook,
    product_duplicates,
    proposals,
    purchases,
    recipe_resolution,
    reread_older,
    unconfirmed_bridges,
    upload_batches,
    usda_review,
    vendor_suggestions,
)

log = get_logger(__name__)

# A draft whose job is still reading is counted under ``reading``; a draft whose job
# failed is the ``receipt_failed`` row. Either way it is not also a receipt row. Once
# the purchase is past draft, its own status decides and the failed job is history.
_RECEIPTS_SQL = text(
    """
    SELECT p.id, p.status, p.source, p.purchased_at, p.created_at,
           p.vendor_location_id IS NULL AS needs_location,
           count(pl.id) FILTER (WHERE pl.line_kind = 'item') AS item_lines,
           p.total, p.tax, p.flags,
           coalesce(sum(CASE WHEN pl.line_kind = 'discount' THEN -abs(pl.line_total)
                             ELSE pl.line_total END), 0) AS lines_sum,
           bool_or(pl.line_kind = 'tax') AS has_tax_line,
           count(pl.id) FILTER (WHERE 'not_in_scan' = ANY(pl.flags)) AS unscanned,
           v.name AS store
    FROM purchase p
    LEFT JOIN purchase_line pl ON pl.purchase_id = p.id AND pl.removed_at IS NULL
    LEFT JOIN vendor_location vl ON vl.id = p.vendor_location_id
    LEFT JOIN vendor v ON v.id = vl.vendor_id
    WHERE p.status IN ('draft', 'reviewed')
      AND NOT EXISTS (
          SELECT 1 FROM ingest_job j
          WHERE j.purchase_id = p.id
            AND (j.status IN ('pending', 'running') OR (j.status = 'failed' AND p.status = 'draft'))
      )
    GROUP BY p.id, v.name
    """
)

# A failed read needs a person only while its purchase is missing or still a draft:
# committing the draft directly settles it without touching the job.
_FAILED_SQL = text(
    """
    SELECT j.id, j.created_at, j.last_error
    FROM ingest_job j
    LEFT JOIN purchase p ON p.id = j.purchase_id
    WHERE j.status = 'failed' AND (p.id IS NULL OR p.status = 'draft')
    """
)

_READING_SQL = text(
    """
    SELECT count(*) AS n, min(created_at) AS oldest_at,
           (SELECT max(created_at) FROM ingest_stage_result) AS last_progress_at
    FROM (
        SELECT created_at FROM ingest_job WHERE status IN ('pending', 'running')
        UNION ALL  -- a receipt being read again counts as one being read (04, 2S)
        SELECT created_at FROM line_reread WHERE status IN ('pending', 'running')
    ) AS reading
    """
)

# Product captures being identified (2L): one per capture, by how it arrived.
_PRODUCT_READING_SQL = text(
    """
    SELECT count(*) FILTER (WHERE c.channel = 'photo') AS photos,
           count(*) FILTER (WHERE c.channel IN ('clip', 'paste_url')) AS pages,
           min(j.created_at) AS oldest_at,
           (SELECT max(created_at) FROM product_stage_result) AS last_progress_at
    FROM product_job j JOIN product_capture c ON c.id = j.product_capture_id
    WHERE j.status IN ('pending', 'running')
    """
)


def _day(moment: datetime) -> str:
    """A short date such as Sep 24, in the household's timezone: the day the person remembers.

    Another year's date carries its year (Jul 30, 2020). Without it an old
    receipt, or one whose year was misread, looked like one from this summer.
    """
    zone = ZoneInfo(get_settings().household_timezone)
    local = moment.astimezone(zone)
    if local.year != datetime.now(zone).year:
        return f"{local:%b} {local.day}, {local.year}"
    return f"{local:%b} {local.day}"


def _lines(n: int) -> str:
    return f"{n} line" if n == 1 else f"{n} lines"


def _check(r) -> purchases.ReadingCheck:
    """The purchase API's reading check, from this query's sums (one rule, two feeds)."""
    lines_sum = r["lines_sum"]
    if r["tax"] is not None and not r["has_tax_line"]:
        lines_sum += r["tax"]
    return purchases.assess(
        source=r["source"],
        status=r["status"],
        flags=r["flags"] or [],
        lines_sum=lines_sum,
        total=r["total"],
        item_lines=r["item_lines"],
        unscanned=r["unscanned"],
    )


def _which(noun: str, store: str | None, day: str) -> str:
    """ "Vallarta Market receipt from Oct 12", or "Oct 12 receipt" before a store is set.

    The day alone left two receipts from one day reading the same (QA 2026-10-12).
    """
    return f"{store} {noun} from {day}" if store else f"{day} {noun}"


async def _receipts(db: AsyncSession) -> list[InboxItem]:
    items = []
    for r in (await db.execute(_RECEIPTS_SQL)).mappings():
        noun = "receipt" if r["source"] == "receipt" else "purchase"
        which = _which(noun, r["store"], _day(r["purchased_at"]))
        check = _check(r)
        if check.held:
            # Ruling R2 (#121): far off its printed total, so it says so before it
            # is opened, and the review opens on the gap and the flagged lines.
            items.append(
                InboxItem(
                    kind="receipt_held",
                    title=f"The {_which('receipt', r['store'], _day(r['purchased_at']))} "
                    "needs a careful look",
                    detail=(
                        f"Its lines add up to ${check.lines_total:.2f}, but the receipt says "
                        f"${r['total']:.2f}. The flagged lines are shown first."
                    ),
                    action_label="Review",
                    action_route=f"/shop/purchases/{r['id']}",
                    created_at=r["created_at"],
                )
            )
            continue
        if r["item_lines"] == 0 and r["status"] != "reviewed":
            # Choosing a location is not the job when nothing was read: the lines
            # are, from the receipt image beside them.
            detail = "No lines could be read. Add them from the receipt image."
            action = "Add lines"
        elif r["needs_location"]:
            detail = f"{_lines(r['item_lines'])} read. Choose where you shopped to commit it."
            action = "Choose location"
        elif r["status"] == "reviewed":
            detail = "Reopened for a correction. Review it and commit it again."
            action = "Review"
        else:
            detail = f"{_lines(r['item_lines'])} ready to review and commit."
            action = "Review"
        items.append(
            InboxItem(
                kind="receipt",
                title=f"Finish the {which}",
                detail=detail,
                action_label=action,
                action_route=f"/shop/purchases/{r['id']}",
                created_at=r["created_at"],
                # "Adds up" or "Check the lines" beside it, before it is opened.
                trust=check.trust if check.trust != "couldnt_read" else None,
                gap=purchases.reading_gap(check),
            )
        )
    return items


async def _failed_reads(db: AsyncSession) -> list[InboxItem]:
    return [
        InboxItem(
            kind="receipt_failed",
            title="A receipt couldn't be read",
            detail="Retry it, or enter it by hand.",
            action_label="Open receipt",
            # The job itself: the Receipts list shows only the newest jobs.
            action_route=f"/shop/receipts?job={r['id']}",
            created_at=r["created_at"],
            error_code=r["last_error"],
        )
        for r in (await db.execute(_FAILED_SQL)).mappings()
    ]


async def _identify(db: AsyncSession) -> list[InboxItem]:
    groups = await identify_queue.to_identify(db)
    if not groups:
        return []
    lines = sum(g["line_count"] for g in groups)
    oldest = min(
        datetime.fromisoformat(line["purchased_at"]) for g in groups for line in g["lines"]
    )
    noun = "receipt line" if lines == 1 else "receipt lines"
    return [
        InboxItem(
            kind="identify",
            title=f"{lines} {noun} to identify",
            detail="Match them once and each vendor's alias is learned for next time.",
            action_label="Review lines",
            action_route="/shop/receipts/identify",
            created_at=oldest,
        )
    ]


# What each normalization failure needs, the action that fixes every product
# missing only that, and the detail line when it is the only reason.
_BRIDGE_FIX = {
    "no_pack": (
        "a pack size",
        "Set packs",
        "Set each pack on Needs a bridge; the count drops as you go.",
    ),
    "no_bunch_weight": (
        "a bunch weighed",
        "Weigh bunches",
        "Their prices compare per bunch until one bunch is weighed, then by weight.",
    ),
    "no_density": ("a density", "Add densities", "Each is added once, on its ingredient."),
    "unknown_measure": ("a measure", "Add measures", "Each is added once, on its ingredient."),
    "no_qty": ("a quantity", "Check products", "A price was recorded without a quantity."),
}


async def _bridges(db: AsyncSession) -> list[InboxItem]:
    # One aggregate row, like every other queue (#186): a naming batch of 70
    # products would otherwise bury Home under one row each. needs_bridge groups
    # by product and failure reason, so a product failing two ways counts once
    # in the title and under each reason in the detail.
    rows = await pricebook.needs_bridge(db)
    if not rows:
        return []
    products: set[uuid.UUID] = set()
    by_reason: dict[str, set[uuid.UUID]] = {}
    for row in rows:
        products.add(row["product_id"])
        by_reason.setdefault(row["status"], set()).add(row["product_id"])
    count = len(products)
    noun, verb, their = ("product", "needs", "its") if count == 1 else ("products", "need", "their")
    order = list(_BRIDGE_FIX)
    reasons = sorted(by_reason, key=lambda s: order.index(s) if s in order else len(order))
    if len(reasons) == 1:
        need, label, detail = _BRIDGE_FIX.get(reasons[0], _BRIDGE_FIX["no_qty"])
    else:
        need, label = "a bridge", "Review"
        # "12 need a pack size, 3 a density and 1 a measure."
        parts = []
        for i, reason in enumerate(reasons):
            n = len(by_reason[reason])
            what = _BRIDGE_FIX.get(reason, _BRIDGE_FIX["no_qty"])[0]
            parts.append(f"{n} {('needs ' if n == 1 else 'need ') if i == 0 else ''}{what}")
        detail = f"{', '.join(parts[:-1])} and {parts[-1]}."
    return [
        InboxItem(
            kind="bridge",
            title=f"{count} {noun} {verb} {need} before {their} prices compare",
            detail=detail,
            action_label=label,
            action_route="/catalog/bridges#products",
            created_at=min(row["first_observed_at"] for row in rows),
        )
    ]


async def _suggestions(db: AsyncSession) -> list[InboxItem]:
    count, oldest, tools = await vendor_suggestions.oldest_awaiting(db)
    if not count or oldest is None:
        return []
    noun = "vendor suggestion" if count == 1 else "vendor suggestions"
    source = f"From {', '.join(tools)}. " if tools else ""
    return [
        InboxItem(
            kind="vendor_suggestions",
            title=f"{count} {noun} to review",
            detail=f"{source}Nothing changes until you accept one.",
            action_label="Review",
            action_route="/catalog/vendors?suggestions=1",
            created_at=oldest,
        )
    ]


async def _link(db: AsyncSession) -> list[InboxItem]:
    count, oldest = (
        await db.execute(
            select(func.count(), func.min(Ingredient.created_at)).where(
                Ingredient.active, Ingredient.reconcile_state == "unreviewed"
            )
        )
    ).one()
    if not count or oldest is None:
        return []
    noun = "ingredient" if count == 1 else "ingredients"
    return [
        InboxItem(
            kind="link",
            title=f"{count} {noun} to link to the standard list",
            detail="Give each its standard name so spellings and USDA data line up.",
            action_label="Review",
            action_route="/catalog/ingredients/link",
            created_at=oldest,
        )
    ]


async def _usda(db: AsyncSession) -> list[InboxItem]:
    # DV7: once linking is done, or as soon as a linked ingredient has suggestions.
    found = await usda_review.review_list(db)
    if not found.loaded or not found.groups:
        return []
    unreviewed = (
        await db.execute(
            select(func.count()).where(
                Ingredient.active, Ingredient.reconcile_state == "unreviewed"
            )
        )
    ).scalar_one()
    if unreviewed and not any(g.reconcile_state == "linked" for g in found.groups):
        return []
    oldest = (
        await db.execute(
            select(func.min(Ingredient.created_at)).where(
                Ingredient.id.in_([g.ingredient_id for g in found.groups])
            )
        )
    ).scalar_one()
    count = len(found.groups)
    noun = "ingredient has" if count == 1 else "ingredients have"
    return [
        InboxItem(
            kind="usda",
            title=f"{count} {noun} USDA densities to review",
            detail="Suggestions from USDA. What you accept here counts as checked.",
            action_label="Review",
            action_route="/catalog/bridges#usda",
            created_at=oldest,
        )
    ]


async def _unconfirmed_bridges(db: AsyncSession) -> list[InboxItem]:
    # Issue 356: one row for every density and measure nobody has checked.
    count, oldest = await unconfirmed_bridges.waiting(db)
    if not count or oldest is None:
        return []
    noun, verb = ("bridge value", "waits") if count == 1 else ("bridge values", "wait")
    return [
        InboxItem(
            kind="unconfirmed_bridges",
            title=f"{count} {noun} {verb} for a check",
            detail="Densities and measures saved as unconfirmed. Check them against a label.",
            action_label="Check",
            action_route="/catalog/bridges#unconfirmed",
            created_at=oldest,
        )
    ]


async def _new_products(db: AsyncSession) -> list[InboxItem]:
    rows = await proposals.list_pending(db, limit=1000)
    new = [p for p in rows if p.kind == "new_product"]
    if not new:
        return []
    oldest = new[0]
    noun = "product" if len(new) == 1 else "products"
    return [
        InboxItem(
            kind="new_product",
            title=f"{len(new)} {noun} to review",
            detail="Check what was read, choose the ingredient, and accept or reject.",
            action_label="Review",
            action_route=f"/catalog/products/review/{oldest.id}",
            created_at=oldest.created_at,
        )
    ]


async def _product_updates(db: AsyncSession) -> list[InboxItem]:
    rows = await proposals.list_pending(db, limit=1000)
    updates = [p for p in rows if p.kind == "product_update"]
    if not updates:
        return []
    noun = "product update" if len(updates) == 1 else "product updates"
    return [
        InboxItem(
            kind="product_update",
            title=f"{len(updates)} {noun} to review",
            detail="The lookup helper found something new about products you have.",
            action_label="Review",
            action_route=f"/catalog/products/review/{updates[0].id}",
            created_at=updates[0].created_at,
        )
    ]


async def _rereads(db: AsyncSession) -> list[InboxItem]:
    """Re-read proposals ready with changes, one aggregate row (04, 2S)."""
    rows = (
        await db.execute(
            select(LineReread.id, LineReread.purchase_id, LineReread.created_at)
            .where(LineReread.status == "ready")
            .order_by(LineReread.created_at)
        )
    ).all()
    if not rows:
        return []
    noun = "re-read receipt" if len(rows) == 1 else "re-read receipts"
    return [
        InboxItem(
            kind="reread",
            title=f"{len(rows)} {noun} to review",
            detail="Today's reading would change their lines. Nothing changes until you apply it.",
            action_label="Review",
            action_route=f"/shop/purchases/{rows[0].purchase_id}/reread",
            created_at=rows[0].created_at,
        )
    ]


async def _older_rules(db: AsyncSession) -> list[InboxItem]:
    """Drafts read with older line rules, one aggregate row (04, 2S; issue 382)."""
    n, oldest = await reread_older.count(db)
    if not n or oldest is None:
        return []
    noun, verb = ("draft was", "it") if n == 1 else ("drafts were", "them")
    return [
        InboxItem(
            kind="older_rules",
            title=f"{n} {noun} read with older rules",
            detail="Re-checking is instant and asks no model. Nothing changes until you apply it.",
            action_label=f"Re-check {verb}",
            action_route="/shop/receipts/recheck",
            created_at=oldest,
        )
    ]


async def _duplicates(db: AsyncSession) -> list[InboxItem]:
    pairs = await product_duplicates.find_duplicates(db)
    if not pairs:
        return []
    noun = "possible duplicate product" if len(pairs) == 1 else "possible duplicate products"
    return [
        InboxItem(
            kind="duplicates",
            title=f"{len(pairs)} {noun}",
            detail="The same thing entered twice, it seems. Merge them or say they differ.",
            action_label="Review",
            action_route="/catalog/products?duplicates=1",
            created_at=min(max(d.a.created_at, d.b.created_at) for d in pairs),
        )
    ]


async def _ingredient_duplicates(db: AsyncSession) -> list[InboxItem]:
    pairs = await ingredient_duplicates.find_duplicates(db)
    if not pairs:
        return []
    noun = "possible duplicate ingredient" if len(pairs) == 1 else "possible duplicate ingredients"
    return [
        InboxItem(
            kind="ingredient_duplicates",
            title=f"{len(pairs)} {noun}",
            detail="One food entered twice, it seems. Merge them or say they differ.",
            action_label="Review",
            action_route="/catalog/ingredients/link#duplicates",
            created_at=min(max(d.a.created_at, d.b.created_at) for d in pairs),
        )
    ]


async def _catalog_cleanup(db: AsyncSession) -> list[InboxItem]:
    n = await catalog_cleanup.count(db)
    if not n:
        return []
    return [
        InboxItem(
            kind="catalog_cleanup",
            title=f"Tidy the catalog: {n} {'suggestion' if n == 1 else 'suggestions'}",
            detail="Categories, names, USDA links and duplicates the catalog's checks found.",
            action_label="Review",
            action_route="/catalog/cleanup",
            created_at=datetime.now(UTC),
        )
    ]


async def _posted_prices(db: AsyncSession) -> list[InboxItem]:
    changes = await posted_price_changes.pending(db)
    if not changes:
        return []
    n = len(changes)
    return [
        InboxItem(
            kind="posted_prices",
            title=f"{n} posted {'price' if n == 1 else 'prices'} changed",
            detail="Accept the ones to record. Posted prices are not counted in cheapest.",
            action_label="Review",
            action_route="/catalog/products/posted-prices",
            created_at=changes[0]["created_at"],
        )
    ]


async def _recipes(db: AsyncSession) -> list[InboxItem]:
    # The same count the resolve page shows (07, 3C; UI-7.2): one row however
    # many names wait, like the identify row, which is untouched (criterion 18).
    names, recipes, oldest = await recipe_resolution.queue_counts(db)
    if not names or oldest is None:
        return []
    noun = "recipe name" if names == 1 else "recipe names"
    where = "1 recipe" if recipes == 1 else f"{recipes} recipes"
    return [
        InboxItem(
            kind="recipe",
            title=f"{names} {noun} to resolve",
            detail=f"In {where}. Say once which ingredient each name means.",
            action_label="Resolve",
            action_route="/cook/recipes/resolve",
            created_at=oldest,
        )
    ]


def _earliest(*moments: datetime | None) -> datetime | None:
    present = [m for m in moments if m is not None]
    return min(present) if present else None


def _latest(*moments: datetime | None) -> datetime | None:
    present = [m for m in moments if m is not None]
    return max(present) if present else None


async def _reading(db: AsyncSession) -> InboxReading:
    row = (await db.execute(_READING_SQL)).mappings().one()
    products = (await db.execute(_PRODUCT_READING_SQL)).mappings().one()
    oldest = _earliest(row["oldest_at"], products["oldest_at"])
    progress = _latest(row["last_progress_at"], products["last_progress_at"])
    stall = timedelta(minutes=get_settings().ingest_stall_minutes)
    now = datetime.now(UTC)
    # Lookups have their own line, only once the oldest has waited past the limit.
    waiting = await lookups.counts(db)
    overdue = waiting["since"] is not None and now - waiting["since"] > stall
    # Stalled means nothing is moving, not that something has waited: a batch of
    # receipts on a slow model keeps its last one waiting well past the limit
    # while the worker finishes a stage every minute or two.
    progress_of = await upload_batches.reading_progress(db, row["n"])
    return InboxReading(
        batch_done=progress_of.done if progress_of else None,
        batch_of=progress_of.of if progress_of else None,
        minutes_left=progress_of.minutes_left if progress_of else None,
        count=row["n"],
        photos=products["photos"],
        pages=products["pages"],
        lookups_overdue=waiting["waiting"] if overdue else 0,
        lookups_since=waiting["since"] if overdue else None,
        oldest_at=oldest,
        stalled=oldest is not None
        and now - oldest > stall
        and (progress is None or now - progress > stall),
    )


# The order of Needs you: receipts first, since a draft is the work only a person
# who shopped can finish; then products and prices; then the catalog's backlog,
# which is never done and would otherwise crowd the receipts out of a phone's
# first screen. Oldest first within a group (amended 2026-11-12).
async def _backups(db: AsyncSession) -> list[InboxItem]:
    """The nightly backup needs a person: the drive is away, the disk is full, a
    run failed (Part 1, d7).

    An inbox row because nothing the system can do on its own fixes it, which is
    the rule for what belongs here. "Not set up" is not a row: a deployment that
    has deliberately no backup drive is not waiting on anybody. The reason comes
    from the check's own summary, so the row and Settings never disagree, and the
    recovery step is one sentence rather than a pointer to a document.
    """
    from app.services.health import check_backup

    check = await check_backup(db)
    if check.status == "ok":
        return []
    if (check.detail or {}).get("configured") is not True:
        return []
    return [
        InboxItem(
            kind="backups",
            title="Backups need you",
            detail=f"{check.summary}. Plug in the backup drive, then run make up on the host.",
            action_label="Open system",
            action_route="/settings/system",
            # The row is about the state now, not about a past event: it clears
            # when a backup succeeds, so it sorts as current.
            created_at=datetime.now(UTC),
        )
    ]


_GROUP: dict[str, int] = {
    # Backups first: a drive that is away loses data every night it stays away,
    # and no other row is about losing what is already recorded.
    "backups": 0,
    "receipt": 0,
    "receipt_held": 0,
    "receipt_failed": 0,
    "identify": 0,
    "reread": 0,
    "older_rules": 0,
    "bridge": 2,
    "unconfirmed_bridges": 2,
    "usda": 2,
    "link": 2,
    "ingredient_duplicates": 2,
    "catalog_cleanup": 2,
    "recipe": 2,
}

_KINDS: list[tuple[str, Callable[[AsyncSession], Awaitable[list[InboxItem]]]]] = [
    ("receipt", _receipts),
    ("receipt_failed", _failed_reads),
    ("identify", _identify),
    ("bridge", _bridges),
    ("vendor_suggestions", _suggestions),
    ("link", _link),
    ("usda", _usda),
    ("unconfirmed_bridges", _unconfirmed_bridges),
    ("new_product", _new_products),
    ("product_update", _product_updates),
    ("reread", _rereads),
    ("older_rules", _older_rules),
    ("duplicates", _duplicates),
    ("ingredient_duplicates", _ingredient_duplicates),
    ("catalog_cleanup", _catalog_cleanup),
    ("posted_prices", _posted_prices),
    ("recipe", _recipes),
    ("flyer_offers", flyer_inbox.offers),
    ("flyer_sources", flyer_inbox.sources),
    ("backups", _backups),
]


async def inbox(db: AsyncSession) -> InboxOut:
    items: list[InboxItem] = []
    counts: dict[str, int] = {}
    for kind, compute in _KINDS:
        try:
            found = await compute(db)
        except Exception:
            # Say which kind failed, then let the request fail: never a partial list.
            log.exception("inbox.kind_failed", extra={"kind": kind})
            raise
        counts[kind] = len(found)
        items.extend(found)
    items.sort(key=lambda item: (_GROUP.get(item.kind, 1), item.created_at))
    reading = await _reading(db)
    log.info("inbox", extra={"counts": counts, "reading": reading.count})
    return InboxOut(items=items, reading=reading)
