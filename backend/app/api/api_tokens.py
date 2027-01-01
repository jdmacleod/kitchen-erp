from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.identity import ApiTokenCreate, ApiTokenCreated, ApiTokenList, ApiTokenOut
from app.services import identity

router = APIRouter(prefix="/api-tokens", tags=["api-tokens"])


@router.get("", response_model=ApiTokenList)
async def list_tokens(user: CurrentUser, db: DbSession) -> ApiTokenList:
    return ApiTokenList(
        items=[ApiTokenOut.model_validate(t) for t in await identity.list_api_tokens(db, user)]
    )


@router.post("", response_model=ApiTokenCreated, status_code=status.HTTP_201_CREATED)
async def create_token(
    payload: ApiTokenCreate, user: CurrentUser, db: DbSession, response: Response
) -> ApiTokenCreated:
    """Makes a token and shows it once.

    Takes no Idempotency-Key: a kept answer would keep the token in the clear (#635).
    A repeat makes a second token, which the list shows and a person can revoke.
    """
    response.headers["Cache-Control"] = "no-store"
    token, plaintext = await identity.create_api_token(db, user, payload.name, payload.scopes)
    return ApiTokenCreated(token=ApiTokenOut.model_validate(token), plaintext=plaintext)


@router.post("/{token_id}/revoke", response_model=ApiTokenOut)
async def revoke_token(token_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ApiTokenOut:
    return ApiTokenOut.model_validate(await identity.revoke_api_token(db, user, token_id))
