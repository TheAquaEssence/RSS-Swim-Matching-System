"""HTTP routes for editing color and style rankings."""

from pathlib import Path
from typing import Callable, NotRequired, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend import maintenance_contracts as wire
from backend.api_contracts import Success, operation
from backend.edit_versions import StaleEdit, digest, require_current
from backend.request_validation import InvalidRequest, NonBlank, Purpose, RecordId, read_body
from backend.services.rankings_editor import build_ranking_rows, draft_orders
from backend.services.storage import read_csv_file, write_csv_file
from core.reference_values import is_retired
from core.roster_scope import InputValidationError


RANKING_EDITOR_CONFIGS = {
    "swimmer_type_color_rankings": {
        "rankings_key": "swimmer_type_color_rankings",
        "lookup_key": "personality_colors",
        "item_id_col": "color_id",
        "item_name_col": "color_name",
        "item_singular": "color",
        "item_plural": "colors",
        "kind": "color",
    },
    "swimmer_type_style_rankings": {
        "rankings_key": "swimmer_type_style_rankings",
        "lookup_key": "instructor_styles",
        "item_id_col": "style_id",
        "item_name_col": "style_name",
        "item_singular": "style",
        "item_plural": "styles",
        "kind": "style",
    },
}


class RankingItem(TypedDict):
    retired: NotRequired[bool]
    client_key: NonBlank
    name: NonBlank
    id: NotRequired[str | RecordId | None]
    is_new: NotRequired[bool]
    rank: NotRequired[RecordId]


class SwimmerRanking(TypedDict):
    id: NonBlank | RecordId
    item_keys: list[NonBlank]


class RankingsSave(Purpose):
    items: list[RankingItem]
    swimmer_types: list[SwimmerRanking]
    version: NotRequired[NonBlank]


def create_rankings_router(
    *,
    get_setting_path: Callable[[str], Path | None],
    get_edit_source: Callable[[Path], Path],
    get_writable_setting_path: Callable[[str], Path | None],
    no_cache_headers: dict[str, str],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/rankings_editor/load", **operation("loadRankings", wire.Rankings, Purpose))
    async def rankings_editor_load(request: Request):
        body = await read_body(request, Purpose)
        purpose = body["purpose"]

        config = RANKING_EDITOR_CONFIGS.get(purpose)
        if not config:
            return JSONResponse({"ok": False, "error": "Invalid purpose"}, status_code=400, headers=no_cache_headers)

        rankings_path = get_setting_path(config["rankings_key"])
        lookup_path = get_setting_path(config["lookup_key"])
        types_path = get_setting_path("swimmer_types")

        if not (rankings_path and lookup_path and types_path):
            missing = next(label for label, path in (
                ("rankings", rankings_path), ("lookup", lookup_path), ("swimmer_types", types_path),
            ) if not path)
            return JSONResponse(
                {"ok": False, "error": f"{missing} file not configured"},
                status_code=400,
                headers=no_cache_headers,
            )

        try:
            rankings_path = get_edit_source(rankings_path)
            lookup_path = get_edit_source(lookup_path)
            _, rankings_rows = read_csv_file(rankings_path)
            _, lookup_rows = read_csv_file(lookup_path)
            _, types_rows = read_csv_file(types_path)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500, headers=no_cache_headers)

        item_id_col = config["item_id_col"]
        item_name_col = config["item_name_col"]

        retired = {row[item_id_col].strip() for row in lookup_rows if is_retired(row)}
        item_names = {
            row[item_id_col].strip(): row.get(item_name_col, row[item_id_col]) for row in lookup_rows
        }

        orders = draft_orders(rankings_rows, lookup_rows, types_rows, item_id_col)
        swimmer_types_out = []
        for row in types_rows:
            type_id = row.get("swimmer_type_id", "").strip()
            items = [
                {
                    "client_key": f"existing-{item_id}", "id": item_id, "name": item_names[item_id], "rank": rank,
                    **({"retired": True} if item_id in retired else {}),
                }
                for rank, item_id in enumerate(orders[type_id], 1)
            ]
            swimmer_types_out.append({
                "id": type_id,
                "name": row.get("swimmer_type_name", type_id),
                "items": items,
            })

        return JSONResponse({
            "ok": True,
            "purpose": purpose,
            "version": digest([rankings_rows, lookup_rows, types_rows]),
            "kind": config["kind"],
            "item_singular": config["item_singular"],
            "item_plural": config["item_plural"],
            "rankings_path": str(rankings_path),
            "lookup_path": str(lookup_path),
            "swimmer_types": swimmer_types_out,
        }, headers=no_cache_headers)

    @router.post("/api/rankings_editor/save", **operation("saveRankings", Success, RankingsSave))
    async def rankings_editor_save(request: Request):
        body = await read_body(request, RankingsSave)
        purpose = body["purpose"]
        swimmer_types = body["swimmer_types"]
        items = body["items"]

        config = RANKING_EDITOR_CONFIGS.get(purpose)
        if not config:
            return JSONResponse({"ok": False, "error": "Invalid purpose"}, status_code=400, headers=no_cache_headers)
        rankings_path = get_setting_path(config["rankings_key"])
        lookup_path = get_setting_path(config["lookup_key"])
        types_path = get_setting_path("swimmer_types")
        if not (rankings_path and lookup_path and types_path):
            raise InvalidRequest("Rankings, lookup or swimmer types file not configured")

        item_id_col = config["item_id_col"]
        item_name_col = config["item_name_col"]
        try:
            lookup_headers, lookup_rows = read_csv_file(get_edit_source(lookup_path))
            retired = {row[item_id_col].strip() for row in lookup_rows if is_retired(row)}
            if retired or "version" in body:
                _, current_rows = read_csv_file(get_edit_source(rankings_path))
            _, types_rows = read_csv_file(types_path)
        except Exception:
            return JSONResponse(
                {"ok": False, "error": "Failed to read rankings lookup files"},
                status_code=500,
                headers=no_cache_headers,
            )
        try:
            if "version" in body:
                require_current(body["version"], digest([current_rows, lookup_rows, types_rows]))
        except StaleEdit as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=409, headers=no_cache_headers)
        try:
            updated_lookup_rows, rows, lookup_updated = build_ranking_rows(
                items, swimmer_types, lookup_headers, lookup_rows, types_rows, item_id_col, item_name_col,
            )
            if retired:
                orders = draft_orders(current_rows, lookup_rows, types_rows, item_id_col)
                for row in rows:
                    item_id = row[item_id_col]
                    order = orders[row["swimmer_type_id"]]
                    if item_id in retired and order.index(item_id) + 1 != int(row["rank"]):
                        raise InvalidRequest("Retired values must keep their saved ranks")
        except InputValidationError as exc:
            raise InvalidRequest(str(exc)) from exc
        rankings_path = get_writable_setting_path(config["rankings_key"])
        lookup_path = get_writable_setting_path(config["lookup_key"])
        if not (rankings_path and lookup_path):
            raise InvalidRequest("Rankings or lookup file not configured")

        try:
            write_csv_file(lookup_path, lookup_headers, updated_lookup_rows)
            write_csv_file(rankings_path, ["swimmer_type_id", item_id_col, "rank"], rows)
        except Exception:
            return JSONResponse(
                {"ok": False, "error": "Failed to save rankings files"},
                status_code=500,
                headers=no_cache_headers,
            )

        return JSONResponse({
            "ok": True,
            "lookup_updated": lookup_updated,
            "workbook_synced": False,
            "workbook_warning": "",
        }, headers=no_cache_headers)

    return router
