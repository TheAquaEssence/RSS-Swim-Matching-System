"""XAI Dashboard routes — FastAPI APIRouter.

Replaces frontend/xai_dashboard/app.py (Flask) as the server for the
explainability dashboard.  All routes live under the /xai prefix.

DataManager and WhatIfEngine are imported unchanged from the existing
frontend package — no logic is duplicated here.

Design note: create_xai_router accepts a *get_job_dir* callable rather
than a static path so the router always serves data from the most-recent
completed solver job without needing an explicit reload call.
"""
from pathlib import Path
from typing import Annotated, Callable, Literal, NotRequired, Optional, TypedDict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.templating import Jinja2Templates
from pydantic import Field

from backend import maintenance_contracts as wire
from backend.api_contracts import operation
from backend.edit_versions import StaleEdit, require_current
from backend.request_validation import InvalidRequest, NonBlank, read_body
from frontend.xai_dashboard.data_manager import DataManager, match_swimmer_ids
from core.roster_scope import InputValidationError
from frontend.xai_dashboard.what_if import WhatIfEngine

_XAI_DIR = Path(__file__).resolve().parent.parent / "frontend" / "xai_dashboard"
_TEMPLATES_DIR = _XAI_DIR / "templates"
_NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


class _ExplanationRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handle_explanation(request: Request):
            try:
                return await handle(request)
            except StaleEdit:
                return JSONResponse(
                    {"ok": False, "error": "A newer run is available. Reload the explanations."},
                    status_code=409, headers=_NO_CACHE_HEADERS,
                )
            except InputValidationError as exc:
                raise HTTPException(status_code=400, detail=str(exc), headers=_NO_CACHE_HEADERS) from exc

        return handle_explanation


class RelaxRequest(TypedDict):
    swimmer_id: NonBlank | int
    constraint: Literal["adapted", "babies", "adults"]


class TuneWeights(TypedDict, total=False):
    # Changing the trait weights would also require new normalization bounds.
    color_vs_style: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class TuneRequest(TypedDict):
    weights: NotRequired[TuneWeights]


def _require_json(content_type: Optional[str]) -> Optional[JSONResponse]:
    """Return a 415 JSONResponse if Content-Type is not application/json.

    Mirrors the @require_json decorator used in the Flask version (H5 fix).
    Browsers cannot set Content-Type: application/json cross-origin without a
    CORS pre-flight, so this acts as a lightweight CSRF mitigation.
    """
    if not content_type or "application/json" not in content_type:
        return JSONResponse(
            {"ok": False, "error": "Content-Type must be application/json"},
            status_code=415,
        )
    return None


def create_xai_router(
    get_job_dir: Callable[[], str],
    source_dir: str = "data/source",
) -> APIRouter:
    """Return a configured APIRouter for the XAI dashboard.

    Args:
        get_job_dir: Zero-argument callable that returns the path to the
                     current solver job directory.  Called on every request
                     so the router always reflects the latest completed job.
        source_dir:  Path to the source data directory (passed to WhatIfEngine).
    """
    router = APIRouter(prefix="/xai", route_class=_ExplanationRoute)
    templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))

    # ------------------------------------------------------------------
    # Helpers — instantiate DataManager / WhatIfEngine per-request so
    # the view is always up-to-date after a new solve.
    # ------------------------------------------------------------------

    def _dm() -> DataManager:
        return DataManager(get_job_dir())

    def _open_run(run: str | None = None) -> tuple[DataManager, str]:
        """Match indexes belong to one run, so a caller can name the run it listed."""
        job_dir = get_job_dir()
        name = Path(job_dir).name
        require_current(run, name)
        return DataManager(job_dir), name

    def _engine(dm: DataManager) -> WhatIfEngine:
        return WhatIfEngine(dm, source_dir=source_dir)

    # ------------------------------------------------------------------
    # Dashboard HTML
    # ------------------------------------------------------------------

    @router.get("/", response_class=HTMLResponse)
    async def dashboard_page(request: Request):
        dm = _dm()
        response = templates.TemplateResponse(
            request,
            "index.html",
            {
                "summary": dm.summary,
                "match_count": len(dm.matches),
            },
        )
        response.headers.update(_NO_CACHE_HEADERS)
        return response

    # ------------------------------------------------------------------
    # GET API routes
    # ------------------------------------------------------------------

    @router.get("/api/matches", **operation("decisions", wire.RunDecisions, error=wire.ExplanationError))
    def api_matches():
        dm, name = _open_run()
        return JSONResponse(
            {"ok": True, "run": name, "summary": dm.summary,
             "matches": dm.matches, "unassigned": dm.unassigned},
            headers=_NO_CACHE_HEADERS,
        )

    @router.get("/api/overview")
    def api_overview():
        dm = _dm()
        return JSONResponse(
            {
                "ok": True,
                "has_result": dm.has_result,
                "summary": dm.summary,
                "confidence_distribution": dm.get_confidence_distribution(),
                "type_breakdown": dm.get_type_breakdown(),
                "flagged": dm.get_flagged_matches_with_reasons(),
            },
            headers=_NO_CACHE_HEADERS,
        )

    @router.get("/api/match/{idx}", **operation("decision", wire.DecisionDetail, error=wire.ExplanationError))
    def api_match_detail(idx: int, run: str | None = None):
        dm, name = _open_run(run)
        match = dm.get_match(idx)
        if not match:
            return JSONResponse({"ok": False, "error": "Match not found"}, status_code=404)

        swimmers = [dm.get_swimmer(sid) for sid in match_swimmer_ids(match)]
        instructor = dm.get_instructor(match["instructor_id"])

        breakdown = None
        if all(swimmers) and instructor:
            breakdown = _engine(dm).score_group(swimmers, instructor)

        return JSONResponse(
            {"ok": True, "run": name, "match": match, "breakdown": breakdown,
             **({"legacy_scoring": True} if dm.uses_legacy_scoring else {}),
             "swimmer": swimmers[0], "instructor": instructor},
            headers=_NO_CACHE_HEADERS,
        )

    @router.get("/api/match/{idx}/alternatives", **operation(
        "decisionAlternatives", wire.DecisionAlternatives, error=wire.ExplanationError))
    def api_match_alternatives(idx: int, run: str | None = None):
        dm, name = _open_run(run)
        match = dm.get_match(idx)
        if not match:
            return JSONResponse({"ok": False, "error": "Match not found"}, status_code=404)

        instr_id = match["instructor_id"]
        profiles = [dm.get_swimmer(sid) for sid in match_swimmer_ids(match)]
        instructor = dm.get_instructor(instr_id)

        if not all(profiles) or not instructor:
            return JSONResponse({"ok": False, "error": "Profile data missing"}, status_code=404)

        engine = _engine(dm)
        current_breakdown = engine.score_group(profiles, instructor)
        current_breakdown["instructor_id"] = instr_id
        current_breakdown["instructor_name"] = instructor.get("name", "")

        alternatives = engine.ranked_replacements(profiles, instr_id)
        return JSONResponse(
            {"ok": True, "run": name, "current": current_breakdown,
             "alternatives": alternatives[:5]},
            headers=_NO_CACHE_HEADERS,
        )

    # ------------------------------------------------------------------
    # POST API routes — all require Content-Type: application/json (H5)
    # ------------------------------------------------------------------

    @router.post("/api/what-if/swap")
    async def api_swap(request: Request):
        err = _require_json(request.headers.get("content-type"))
        if err:
            return err
        data = await request.json()
        if not data or "swimmer_id" not in data or "current_instructor_id" not in data:
            return JSONResponse(
                {"ok": False, "error": "Missing required fields: swimmer_id, current_instructor_id"},
                status_code=400,
            )
        engine = _engine(_dm())
        try:
            result = engine.swap_explore(
                swimmer_id=data["swimmer_id"],
                current_instructor_id=data["current_instructor_id"],
            )
        except InputValidationError:
            raise
        except Exception:
            return JSONResponse({"ok": False, "error": "Swap exploration failed"}, status_code=500)
        return {"ok": True, **result}

    @router.post("/api/what-if/relax")
    async def api_relax(request: Request):
        try:
            data = await read_body(request, RelaxRequest)
        except InvalidRequest as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        engine = _engine(_dm())
        try:
            result = engine.relax_constraint(**data)
        except InputValidationError:
            raise
        except Exception:
            return JSONResponse({"ok": False, "error": "Constraint relaxation failed"}, status_code=500)
        if "error" in result:
            return JSONResponse({"ok": False, **result}, status_code=404)
        return {"ok": True, **result}

    @router.post("/api/what-if/tune")
    async def api_tune(request: Request):
        try:
            data = await read_body(request, TuneRequest)
        except InvalidRequest as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        engine = _engine(_dm())
        try:
            results = engine.tune_weights(weights=data.get("weights", {}))
        except InputValidationError:
            raise
        except Exception:
            return JSONResponse({"ok": False, "error": "Weight tuning failed"}, status_code=500)
        return {"ok": True, "hypothetical": True, "results": results}

    @router.post("/api/reload")
    async def api_reload(request: Request):
        """No-op in the per-request design — data is always fresh on next GET.

        Kept for API compatibility with existing dashboard.js callers.
        """
        err = _require_json(request.headers.get("content-type"))
        if err:
            return err
        return JSONResponse({"ok": True}, headers=_NO_CACHE_HEADERS)

    return router
