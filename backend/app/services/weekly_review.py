"""The weekly review: at most ten questions a week, and the same ones all week (22, UI-11).

Each question already waits on a page of its own; nothing is answered or decided here.

    kind         waits on                                  subject
    -----------  ----------------------------------------  --------------------------
    identify     identify_queue.to_identify, per wording   vendor id, space, wording
    proposal     pending product proposals                 proposal id
    pack         pricebook.needs_bridge, without a pack    product id
    recipe_name  recipe names that resolve to nothing      the name as normalized

The first look in a week chooses its questions and keeps them (``weekly_question``), so
that answering one never brings another. An answer given anywhere removes the question,
because what is open is read from those pages' own queries each time. The rules are in
``app.catalog.weekly``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import proposals as merging
from app.catalog import weekly
from app.catalog.weekly import Question
from app.core.config import get_settings
from app.core.errors import ApiError
from app.models import ProductProposal, WeeklyQuestion
from app.services import flyers, identify_queue, pricebook, recipe_resolution

Groups = dict[tuple[str, str], Question]


@dataclass
class Asked:
    id: uuid.UUID
    question: Question


@dataclass
class Review:
    week: date
    items: list[Asked]
    # Questions "Ten more" can still add this week, and those that have faded.
    more: int
    older: int


def _day(moment: datetime) -> date:
    return moment.astimezone(ZoneInfo(get_settings().household_timezone)).date()


async def _wordings(db: AsyncSession, today: date) -> Groups:
    """Receipt lines to identify, by vendor and wording. Lines read without any wording
    have nothing to ask about together, so they stay on their page."""
    since = weekly.year_before(today)
    out: Groups = {}
    for g in await identify_queue.to_identify(db):
        norm = g["raw_text_norm"]
        if not norm:
            continue
        days = {_day(datetime.fromisoformat(line["purchased_at"])) for line in g["lines"]}
        out[(str(g["vendor_id"]), norm)] = Question(
            "identify",
            f"{g['vendor_id']} {norm}",
            norm,
            min(days),
            where=g["vendor_name"],
            bought_days=sum(d >= since for d in days),
            last_bought=max(days),
            settles=g["line_count"],
        )
    return out


@dataclass
class _Use:
    days: int = 0
    last: date | None = None
    recipes: int = 0


async def _uses(
    db: AsyncSession, product_ids: set[uuid.UUID], today: date
) -> dict[uuid.UUID, _Use]:
    """How each product is used, by the bridges page's rule (#592)."""
    if not product_ids:
        return {}
    rows = await db.execute(
        text(
            """
            WITH bought AS (
                SELECT pl.product_id, CAST(b.purchased_at AT TIME ZONE :tz AS date) AS day
                FROM purchase_line pl
                JOIN purchase b ON b.id = pl.purchase_id AND b.status = 'committed'
                WHERE pl.product_id = ANY(:ids) AND pl.line_kind = 'item'
                  AND pl.removed_at IS NULL
            )
            SELECT p.id,
                   (SELECT count(DISTINCT day) FROM bought
                    WHERE product_id = p.id
                      AND day >= :since) AS days,
                   (SELECT max(day) FROM bought WHERE product_id = p.id) AS last,
                   (SELECT count(DISTINCT ri.recipe_id) FROM recipe_ingredient ri
                    JOIN recipe r ON r.id = ri.recipe_id AND r.status <> 'missing'
                    WHERE ri.ingredient_id = p.ingredient_id) AS recipes
            FROM product p WHERE p.id = ANY(:ids)
            """
        ),
        {
            "tz": get_settings().household_timezone,
            "ids": list(product_ids),
            "since": weekly.year_before(today),
        },
    )
    return {r.id: _Use(r.days, r.last, r.recipes) for r in rows}


def _about(proposal: Any) -> uuid.UUID | None:
    """The product a proposal is about, when there already is one."""
    strong = (proposal.match or {}).get("strong") or {}
    found = proposal.product_id or strong.get("product_id")
    return uuid.UUID(str(found)) if found else None


def _proposal(p: Any, use: _Use, group: Question | None) -> Question:
    days, last, settles = use.days, use.last, 1
    if group is not None:
        # Accepting it also identifies the receipt lines it was clipped for.
        days, settles = max(days, group.bought_days), group.settles
        last = max(d for d in (last, group.last_bought) if d is not None)
    return Question(
        "proposal",
        str(p.id),
        str(merging.value(p.fields, "title") or "A product with no name yet"),
        _day(p.created_at),
        bought_days=days,
        last_bought=last,
        recipes=use.recipes,
        settles=settles,
    )


async def _recipe_names(db: AsyncSession) -> list[Question]:
    return [
        Question("recipe_name", name, name, _day(since), recipes=recipes, settles=lines)
        for name, recipes, lines, since in await recipe_resolution.waiting_names(db)
    ]


async def open_questions(db: AsyncSession, today: date) -> dict[tuple[str, str], Question]:
    """Everything the four pages still ask, in a fixed number of queries."""
    groups = await _wordings(db, today)
    rows = await db.execute(
        select(
            ProductProposal.id,
            ProductProposal.created_at,
            ProductProposal.product_id,
            ProductProposal.fields,
            ProductProposal.match,
            ProductProposal.for_vendor_id,
            ProductProposal.for_raw_text_norm,
        ).where(ProductProposal.status == "pending")
    )
    proposals = list(rows)
    packs = [r for r in await pricebook.needs_bridge(db) if r["status"] == "no_pack"]
    about = {p.id: _about(p) for p in proposals}
    uses = await _uses(
        db, {i for i in about.values() if i} | {r["product_id"] for r in packs}, today
    )
    found: list[Question] = []
    clipped = set()
    for p in proposals:
        key = (str(p.for_vendor_id), p.for_raw_text_norm or "")
        product = about[p.id]
        use = uses.get(product, _Use()) if product else _Use()
        found.append(_proposal(p, use, groups.get(key)))
        clipped.add(key)
    found += [replace(q, answered_by_another=key in clipped) for key, q in groups.items()]
    for r in packs:
        use = uses.get(r["product_id"], _Use())
        found.append(
            Question(
                "pack",
                str(r["product_id"]),
                r["name"],
                _day(r["first_observed_at"]),
                bought_days=use.days,
                last_bought=use.last,
                recipes=use.recipes,
                settles=r["observation_count"] + use.recipes,
            )
        )
    found += await _recipe_names(db)
    return {q.key: q for q in found}


async def _first_asked(db: AsyncSession) -> dict[tuple[str, str], date]:
    """The day each question still unanswered was first asked."""
    rows = await db.execute(
        select(WeeklyQuestion.kind, WeeklyQuestion.subject, func.min(WeeklyQuestion.asked_on))
        .where(WeeklyQuestion.closed_at.is_(None))
        .group_by(WeeklyQuestion.kind, WeeklyQuestion.subject)
    )
    return {(kind, subject): day for kind, subject, day in rows}


async def _chosen(db: AsyncSession, week: date) -> list[WeeklyQuestion]:
    return list(
        await db.scalars(
            select(WeeklyQuestion)
            .where(WeeklyQuestion.week == week)
            .order_by(WeeklyQuestion.position)
            .execution_options(populate_existing=True)
        )
    )


async def _close_answered(
    db: AsyncSession, waiting: dict[tuple[str, str], Question], now: datetime
) -> bool:
    """Questions of any week found answered: one that comes up again later is new, and has
    its full eight weeks. Every look records them, since one can be answered and come back
    within a week. The week's own keep their places. True when there were any; the caller
    commits, since doing it here would let another chooser in."""
    asked = await db.execute(
        select(WeeklyQuestion.id, WeeklyQuestion.kind, WeeklyQuestion.subject).where(
            WeeklyQuestion.closed_at.is_(None)
        )
    )
    answered = [i for i, kind, subject in asked if (kind, subject) not in waiting]
    if answered:
        await db.execute(
            update(WeeklyQuestion).where(WeeklyQuestion.id.in_(answered)).values(closed_at=now)
        )
    return bool(answered)


def _offerable(
    waiting: dict[tuple[str, str], Question],
    asked: dict[tuple[str, str], date],
    chosen: list[WeeklyQuestion],
    today: date,
) -> list[Question]:
    """What could still be asked this week, those that help most first."""
    already = {(c.kind, c.subject) for c in chosen}
    return weekly.in_order(
        [
            q
            for key, q in waiting.items()
            if key not in already
            and not q.answered_by_another
            and not weekly.faded(q, asked.get(key), today)
        ]
    )


async def review(db: AsyncSession, *, more: bool = False, now: datetime | None = None) -> Review:
    """This week's questions still open. The first look in a week chooses them; ``more``
    adds up to ten. A week that has nothing to ask yet is looked at again."""
    now = now or datetime.now(UTC)
    today = flyers.today(now)
    week = weekly.week_of(today)
    chosen = await _chosen(db, week)
    if more or not chosen:
        # One chooser at a time; whoever waited sees what the other one chose.
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('weekly', 0))"))
        chosen = await _chosen(db, week)
    waiting = await open_questions(db, today)
    closed = await _close_answered(db, waiting, now)
    asked = await _first_asked(db)
    left = _offerable(waiting, asked, chosen, today)
    if more or not chosen:
        start = len(chosen)
        added = [
            WeeklyQuestion(
                week=week, asked_on=today, kind=q.kind, subject=q.subject, position=start + i
            )
            for i, q in enumerate(left[: weekly.A_WEEK])
        ]
        db.add_all(added)
        await db.commit()
        chosen, left = [*chosen, *added], left[weekly.A_WEEK :]
    elif closed:
        await db.commit()
    items = [
        Asked(c.id, q)
        for c in chosen
        if c.skipped_at is None
        and (q := waiting.get((c.kind, c.subject))) is not None
        and not weekly.faded(q, asked.get(q.key), today)
    ]
    older = sum(weekly.faded(q, asked.get(key), today) for key, q in waiting.items())
    return Review(week, items, len(left), older)


async def skip(db: AsyncSession, question_id: uuid.UUID, now: datetime | None = None) -> None:
    """Put one of this week's questions off until the next week."""
    now = now or datetime.now(UTC)
    row = await db.get(WeeklyQuestion, question_id)
    if row is None or row.week != weekly.week_of(flyers.today(now)):
        raise ApiError(404, "not_found", "That isn't one of this week's questions.")
    row.skipped_at = row.skipped_at or now
    await db.commit()
