"""One answer a phone keeps: the whole of it with an ETag, or 304 when unchanged."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel

from app.services import capture

NOT_MODIFIED: dict[int | str, dict[str, Any]] = {
    304: {"description": "Nothing changed since the ETag in If-None-Match"}
}


def kept_answer(request: Request, answer: BaseModel) -> Response:
    body = answer.model_dump_json().encode()
    etag = capture.etag_for(body)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if capture.etag_matches(request.headers.get("If-None-Match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)
