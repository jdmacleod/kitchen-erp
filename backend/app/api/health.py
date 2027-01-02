from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import DbSession, OptionalUser
from app.core.build_identity import build_identity
from app.core.config import get_settings, is_dev_build
from app.schemas.health import HealthOut
from app.services import health as health_service

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut, response_model_exclude_none=True)
async def health(db: DbSession, user: OptionalUser, response: Response) -> HealthOut:
    result = await health_service.health(db)
    if result.status == "failed":
        response.status_code = 503
    if user is None:
        return HealthOut(status=result.status)
    settings = get_settings()
    build = build_identity(settings.build_version, settings.build_commit)
    migrations = (result.checks or {}).get("migrations")
    current = (migrations.detail or {}).get("current") if migrations else None
    # Sent even with a 503: the navigation needs it most when something is wrong.
    return result.model_copy(
        update={
            "version": build.version,
            "commit": build.commit,
            "is_dev": is_dev_build(build.version, build.commit),
            "built_at": build.built_at,
            "server_address": next(iter(settings.server_addresses), None),
            "features": health_service.features(current),
        }
    )
