"""HTTP routes for editing color and style rankings."""

from pathlib import Path
from typing import Callable, NotRequired, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.request_validation import InvalidRequest, NonBlank, Purpose, RecordId, read_body
from backend.services.rankings_editor import InvalidRankings, build_ranking_rows, validate_ranking_order
from backend.services.storage import read_csv_file, write_csv_file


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


def create_rankings_router(
    *,
    get_setting_path: Callable[[str], Path | None],
    get_writable_setting_path: Callable[[str], Path | None],
    no_cache_headers: dict[str, str],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/rankings_editor/load")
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
            _, rankings_rows = read_csv_file(rankings_path)
            _, lookup_rows = read_csv_file(lookup_path)
            _, types_rows = read_csv_file(types_path)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500, headers=no_cache_headers)

        item_id_col = config["item_id_col"]
        item_name_col = config["item_name_col"]

        # Build item name lookup
        item_names = {row[item_id_col]: row.get(item_name_col, row[item_id_col]) for row in lookup_rows}

        # Build rankings by swimmer type
        rankings_by_type: dict[str, list] = {}
        for row in rankings_rows:
            tid = row.get("swimmer_type_id", "")
            if tid not in rankings_by_type:
                rankings_by_type[tid] = []
            rankings_by_type[tid].append({"id": row[item_id_col], "rank": int(row.get("rank", 999))})

        for tid in rankings_by_type:
            rankings_by_type[tid].sort(key=lambda x: x["rank"])

        swimmer_types_out = []
        for t in types_rows:
            tid = t.get("swimmer_type_id", "")
            ranked = rankings_by_type.get(tid, [])
            # Fallback: append any items not yet ranked
            ranked_ids = {r["id"] for r in ranked}
            for row in lookup_rows:
                if row[item_id_col] not in ranked_ids:
                    ranked.append({"id": row[item_id_col], "rank": len(ranked) + 1})

            items = [
                {
                    "client_key": f"existing-{r['id']}",
                    "id": r["id"],
                    "name": item_names.get(r["id"], r["id"]),
                    "rank": i + 1,
                }
                for i, r in enumerate(ranked)
            ]
            swimmer_types_out.append({
                "id": tid,
                "name": t.get("swimmer_type_name", tid),
                "items": items,
            })

        return JSONResponse({
            "ok": True,
            "purpose": purpose,
            "kind": config["kind"],
            "item_singular": config["item_singular"],
            "item_plural": config["item_plural"],
            "rankings_path": str(rankings_path),
            "lookup_path": str(lookup_path),
            "swimmer_types": swimmer_types_out,
        }, headers=no_cache_headers)

    @router.post("/api/rankings_editor/save")
    async def rankings_editor_save(request: Request):
        body = await read_body(request, RankingsSave)
        purpose = body["purpose"]
        swimmer_types = body["swimmer_types"]
        items = body["items"]

        config = RANKING_EDITOR_CONFIGS.get(purpose)
        if not config:
            return JSONResponse({"ok": False, "error": "Invalid purpose"}, status_code=400, headers=no_cache_headers)
        try:
            validate_ranking_order(items, swimmer_types)
        except InvalidRankings as exc:
            raise InvalidRequest(str(exc)) from exc

        rankings_path = get_writable_setting_path(config["rankings_key"])
        lookup_path = get_writable_setting_path(config["lookup_key"])
        if not rankings_path or not lookup_path:
            return JSONResponse(
                {"ok": False, "error": "Rankings or lookup file not configured"},
                status_code=400,
                headers=no_cache_headers,
            )

        item_id_col = config["item_id_col"]
        item_name_col = config["item_name_col"]
        try:
            lookup_headers, lookup_rows = read_csv_file(lookup_path)
        except Exception:
            return JSONResponse(
                {"ok": False, "error": "Failed to read lookup file"},
                status_code=500,
                headers=no_cache_headers,
            )
        try:
            updated_lookup_rows, rows, lookup_updated = build_ranking_rows(
                items, swimmer_types, lookup_headers, lookup_rows, item_id_col, item_name_col,
            )
        except InvalidRankings as exc:
            raise InvalidRequest(str(exc)) from exc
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
