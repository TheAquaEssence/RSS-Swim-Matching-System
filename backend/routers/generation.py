"""Thin HTTP adapter for the generation application service."""

from __future__ import annotations

import json
from dataclasses import dataclass
from threading import Lock
from typing import Callable, Literal, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.request_validation import InvalidRequest, NonBlank, RecordId, read_body
from backend.services.generation_service import GenerationService


class GenerationRequest(TypedDict, total=False):
    assignment_choice: Literal["keep", "reassign"]
    assignment_fingerprint: NonBlank
    history_source: Literal["csv", "database", "none"]
    # Only legacy requests without a history source may send null.
    selected_session_ids: list[RecordId] | None


@dataclass(frozen=True)
class GenerationRouterDependencies:
    no_cache_headers: dict[str, str]
    settings_lock: Lock
    get_settings: Callable[[], dict]
    try_begin: Callable[[], tuple[bool, int]]
    finish: Callable[[], None]
    create_service: Callable[[], GenerationService]
    clear_rate_limit: Callable[[], None] = lambda: None


def create_generation_router(deps: GenerationRouterDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/generate")
    async def generate(request: Request):
        body = await read_body(request, GenerationRequest, allow_bodyless=True)
        source = body.get("history_source")
        ids = body.get("selected_session_ids", [])
        if source is not None and ids is None:
            raise InvalidRequest("'selected_session_ids' must be an array of session IDs")
        if source == "database":
            if len(set(ids)) != len(ids):
                raise InvalidRequest("Remove duplicate IDs from 'selected_session_ids'")
            selected_session_ids = sorted(ids)
        else:
            # Legacy requests use the selected CSV or no history, never stored sessions.
            selected_session_ids = None if source is None else []

        with deps.settings_lock:
            snapshot = json.loads(json.dumps(deps.get_settings()))
        snapshot["assignment_choice"] = body.get("assignment_choice")
        snapshot["assignment_fingerprint"] = body.get("assignment_fingerprint")
        snapshot["history_source"] = source

        if not snapshot["last_selected_files"].get("classes"):
            return JSONResponse(
                {"ok": False, "error": "classes.csv is required", "error_kind": "invalid_input"},
                status_code=400,
                headers=deps.no_cache_headers,
            )

        can_generate, retry_after = deps.try_begin()
        if not can_generate:
            return JSONResponse(
                {"ok": False, "error": "Generate is rate-limited. Please wait and try again."},
                status_code=429,
                headers={**deps.no_cache_headers, "Retry-After": str(retry_after)},
            )

        try:
            result = deps.create_service().generate(
                snapshot,
                selected_session_ids=body.get("selected_session_ids"),
                request_id=getattr(request.state, "request_id", None),
            )
            if result.job_id:
                request.state.job_id = result.job_id
            if result.status_code == 409:
                deps.clear_rate_limit()
            return JSONResponse(
                result.payload,
                status_code=result.status_code,
                headers=deps.no_cache_headers,
            )
        finally:
            deps.finish()

    return router
