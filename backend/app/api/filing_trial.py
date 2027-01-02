"""How the trial of receipts that file themselves is going (22, 2Z)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.filing_trial import FilingTrialOut
from app.services import filing_trial

router = APIRouter(tags=["receipts"])


@router.get("/receipt-filing/trial", response_model=FilingTrialOut)
async def get_trial(_: CurrentUser, db: DbSession) -> FilingTrialOut:
    trial = await filing_trial.trial(db)
    return FilingTrialOut.model_validate({"target": filing_trial.TARGET, **vars(trial)})
