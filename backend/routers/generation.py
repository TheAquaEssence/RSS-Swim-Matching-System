"""Thin HTTP adapter for the generation application service."""

from __future__ import annotations

import json
from dataclasses import dataclass
from threading import Lock
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.services.generation_service import GenerationService


@dataclass(frozen=True)
class GenerationRouterDependencies:
    no_cache_headers: dict[str, str]
    settings_lock: Lock
    get_settings: Callable[[], dict]
    validate_settings: Callable[[dict], None]
    save_settings: Callable[[dict], None]
    try_begin: Callable[[], tuple[bool, int]]
    finish: Callable[[], None]
    create_service: Callable[[], GenerationService]
    clear_rate_limit: Callable[[], None] = lambda: None


def create_generation_router(deps: GenerationRouterDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/generate")
    async def generate(request: Request):
        try:
            body = await request.json() if await request.body() else {}
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": "Provide a JSON object."}, status_code=400,
                                headers=deps.no_cache_headers)
        ids = body.get("selected_session_ids", [])
        source = body.get("history_source")
        if ("history_source" in body and source not in ("database", "csv", "none")) or (
            source == "database" and (
                not isinstance(ids, list) or any(type(i) is not int or not 0 < i < 2**63 for i in ids)
                or len(set(ids)) != len(ids)
            )
        ):
            return JSONResponse({"ok": False, "error": "Choose a history source and valid session IDs.",
                                 "error_kind": "invalid_input"}, status_code=400, headers=deps.no_cache_headers)
        selected_session_ids = sorted(ids) if source == "database" else []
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
                selected_session_ids=selected_session_ids,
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
