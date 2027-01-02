"""The weekly review (docs/spec/22-less-upkeep-and-dinner.md, UI-11)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.catalog import weekly
from app.schemas.weekly_review import WeeklyQuestionOut, WeeklyReviewOut
from app.services import weekly_review

router = APIRouter(prefix="/weekly-review", tags=["weekly review"])


def _out(review: weekly_review.Review) -> WeeklyReviewOut:
    return WeeklyReviewOut(
        week=review.week,
        items=[
            WeeklyQuestionOut(
                id=a.id,
                kind=a.question.kind,
                subject=a.question.subject,
                title=a.question.title,
                where=a.question.where,
                why=weekly.why(a.question),
            )
            for a in review.items
        ],
        more=review.more,
        older=review.older,
    )


@router.get("", response_model=WeeklyReviewOut)
async def this_week(_: CurrentUser, db: DbSession) -> WeeklyReviewOut:
    """This week's questions still open, chosen at the first look in the week."""
    return _out(await weekly_review.review(db))


@router.post("/more", response_model=WeeklyReviewOut)
async def ten_more(_: CurrentUser, db: DbSession) -> WeeklyReviewOut:
    """Add up to ten more questions to this week."""
    return _out(await weekly_review.review(db, more=True))


@router.post("/{question_id}/skip", status_code=status.HTTP_204_NO_CONTENT)
async def skip(question_id: uuid.UUID, _: CurrentUser, db: DbSession) -> None:
    """Put a question off until the next week. Its own page still shows it."""
    await weekly_review.skip(db, question_id)
