"""The inbox's flyer rows (18, 2U-3): offers to match, and sources whose week went unread.

    kind            source                                          one row per
    --------------  ----------------------------------------------  -----------------
    flyer_offers    watched offers still suggested and valid (F13)  one aggregate row
    flyer_sources   a source's latest ad week ended without a read, source
                    or nothing was published for three weeks

Offers that aren't watched never make a row; they wait under the queue's "Other
offers".
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.schemas.inbox import InboxItem
from app.services import flyer_offers, flyers

OFFER_ROUTE = "/shop/offers/match"


async def offers(db: AsyncSession) -> list[InboxItem]:
    queue = await flyer_offers.offer_queue(db, flyers.today())
    watched = queue["watched"]
    if not watched:
        return []
    n = len(watched)
    noun = "flyer offer" if n == 1 else "flyer offers"
    return [
        InboxItem(
            kind="flyer_offers",
            title=f"{n} {noun} to match",
            detail="Offers for ingredients you watch. Match a name once and next week's "
            "links on its own.",
            action_label="Match offers",
            action_route=OFFER_ROUTE,
            created_at=min(g["first_seen_at"] for g in watched),
        )
    ]


# A source whose circular hasn't been published for this long has probably moved (#592).
QUIET_DAYS = 21

# Each enabled source a person can do something about:
# - its latest ad week ended without a read: the site refused it, or its last attempt is
#   answered and none of them read the week;
# - or its week isn't published yet, and nothing was for ``QUIET_DAYS``: since the start of
#   the last week read or, when none ever was, of the first week asked for. A week that
#   just isn't up yet makes no row, since there is nothing to do but wait.
_UNREAD = f"""
    WITH latest AS (
        SELECT r.ad_source_id, max(r.value) AS week, min(r.value) AS first_week
        FROM lookup_request r WHERE r.kind = 'flyer'
        GROUP BY r.ad_source_id
    ),
    weeks AS (
        SELECT l.ad_source_id, l.week, l.first_week,
               count(DISTINCT r.id) FILTER (WHERE {flyers.USED_A_TRY}) AS attempts,
               bool_or(r.status = 'open') AS waiting,
               bool_or(fr.status IN ('ok', 'empty')) AS read,
               bool_or(fr.status = 'not_allowed') AS refused_by_site,
               max(r.answered_at) AS ended_at
        FROM latest l
        JOIN lookup_request r ON r.ad_source_id = l.ad_source_id AND r.kind = 'flyer'
             AND r.value = l.week
        LEFT JOIN flyer_run fr ON fr.lookup_request_id = r.id
        GROUP BY l.ad_source_id, l.week, l.first_week
    ),
    sources AS (
        SELECT w.*,
               -- A week of refused reports has no runs at all, so every flag may be null.
               NOT coalesce(w.read, false) AND NOT coalesce(w.waiting, false)
                   AND (coalesce(w.refused_by_site, false) OR w.attempts >= :attempts)
                   -- "Check now" after the tries ran out can find it just isn't up yet.
                   AND NOT coalesce((
                       SELECT EXISTS (SELECT 1 FROM flyer_run fr
                                      WHERE fr.lookup_request_id = r.id
                                        AND fr.status = 'unpublished')
                       FROM lookup_request r
                       WHERE r.ad_source_id = w.ad_source_id AND r.value = w.week
                         AND r.kind = 'flyer' AND r.status = 'answered'
                       ORDER BY r.answered_at DESC LIMIT 1), false) AS unread,
               -- The newest report, whatever its week: a new week still waiting for its
               -- first answer doesn't hide a source that has gone quiet.
               (SELECT fr.status = 'unpublished' FROM flyer_run fr
                 WHERE fr.ad_source_id = w.ad_source_id
                 ORDER BY fr.created_at DESC, fr.id DESC LIMIT 1) AS unpublished,
               CAST(coalesce(
                   (SELECT max(r.value) FROM lookup_request r
                      JOIN flyer_run fr ON fr.lookup_request_id = r.id
                     WHERE r.ad_source_id = w.ad_source_id AND fr.status IN ('ok', 'empty')),
                   w.first_week) AS date) + CAST(:quiet AS integer) AS quiet_on
        FROM weeks w
    )
    SELECT w.ad_source_id, w.unread, w.refused_by_site, v.name AS vendor_name,
           CASE WHEN w.unread THEN w.ended_at
                ELSE CAST(w.quiet_on AS timestamp) AT TIME ZONE :tz END AS since,
           vl.name AS location_name, v.id AS vendor_id,
           (SELECT fr.reason FROM flyer_run fr JOIN lookup_request r ON r.id = fr.lookup_request_id
             WHERE r.ad_source_id = w.ad_source_id AND r.value = w.week
               AND fr.status IN ('failed', 'not_allowed')
             ORDER BY fr.created_at DESC LIMIT 1) AS reason,
           (SELECT a.outcome = 'refused' FROM lookup_answer a
              JOIN lookup_request r ON r.id = a.request_id
             WHERE r.ad_source_id = w.ad_source_id AND r.value = w.week
             ORDER BY a.created_at DESC LIMIT 1) AS last_refused
    FROM sources w
    JOIN ad_source s ON s.id = w.ad_source_id
    JOIN vendor_location vl ON vl.id = s.vendor_location_id
    JOIN vendor v ON v.id = vl.vendor_id
    WHERE s.enabled AND vl.active
      AND (w.unread OR (coalesce(w.unpublished, false) AND w.quiet_on <= CAST(:today AS date)))
    ORDER BY since
"""  # noqa: S608 (constants only)


async def sources(db: AsyncSession, now: datetime | None = None) -> list[InboxItem]:
    rows = await db.execute(
        text(_UNREAD),
        {
            "attempts": flyers.ATTEMPTS_PER_WEEK,
            "quiet": QUIET_DAYS,
            "today": flyers.today(now),
            "tz": get_settings().household_timezone,
        },
    )
    items = []
    for r in rows.mappings():
        what = "this week's circular wasn't read"
        if not r["unread"]:
            what = "no new circular for three weeks"
            detail = (
                "The store may have moved it. Check its site, then change the store ids under "
                "Edit circular, or turn the circular off."
            )
        elif r["refused_by_site"]:
            detail = (
                "The store's site doesn't allow reading its circular. Turn the circular off, "
                "or set it up another way."
            )
        elif r["last_refused"]:
            detail = (
                "The adapter needs attention: its report didn't fit. Update the products "
                "helper, then press Check now."
            )
        else:
            detail = (
                f"It couldn't be read: {(r['reason'] or 'no reason given').rstrip('.')}. If the "
                "store moved it, change the store ids under Edit circular, then press Check now."
            )
        items.append(
            InboxItem(
                kind="flyer_sources",
                title=f"{r['vendor_name']} {r['location_name']}: {what}",
                detail=detail,
                action_label="Open the store",
                action_route=f"/catalog/vendors/{r['vendor_id']}",
                created_at=r["since"],
            )
        )
    return items
