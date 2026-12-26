"""FastAPI APIRouter for the Dedup module (mounted at /api/modules/dedup)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.modules.dedup.detectors import TIER_ORDER
from amazon_photos_toolkit.modules.dedup.store import DedupStore


class SelectionUpdate(BaseModel):
    node_id: str = Field(min_length=1, max_length=128)
    selected: bool
    group_id: str = Field(default="", max_length=128)


class SelectionBatchRequest(BaseModel):
    items: list[SelectionUpdate] = Field(min_length=1, max_length=1000)


class BulkSelectionRequest(BaseModel):
    preset: Literal["safe", "all", "clear", "keep_only"]
    group_id: str = ""
    keep_node_id: str = ""


def create_dedup_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    store = DedupStore(ctx.core_db)

    def _apply_clear(_payload: BulkSelectionRequest) -> None:
        store.clear_selections()

    def _apply_safe(_payload: BulkSelectionRequest) -> None:
        batch = [
            (it["node_id"], True, g["group_id"])
            for g in store.get_groups(include_ignored=False)
            if g["tier"] in ("exact", "identical")
            for it in g["items"]
            if it.get("suggested_remove")
        ]
        store.set_selections_batch(batch)

    def _apply_all(_payload: BulkSelectionRequest) -> None:
        batch = [
            (it["node_id"], True, g["group_id"])
            for g in store.get_groups(include_ignored=False)
            for it in g["items"]
            if it.get("suggested_remove")
        ]
        store.set_selections_batch(batch)

    def _apply_keep_only(payload: BulkSelectionRequest) -> None:
        target = store.get_group(payload.group_id)
        if not target or target["ignored"]:
            raise HTTPException(status_code=404, detail="Group not found.")
        batch = [
            (it["node_id"], it["node_id"] != payload.keep_node_id, target["group_id"])
            for it in target["items"]
        ]
        store.set_selections_batch(batch)

    preset_handlers: dict[str, Callable[[BulkSelectionRequest], None]] = {
        "clear": _apply_clear,
        "safe": _apply_safe,
        "all": _apply_all,
        "keep_only": _apply_keep_only,
    }

    @router.get("/stats")
    def api_stats() -> dict[str, Any]:
        return store.compute_stats()

    @router.get("/selected-ids")
    def api_selected_ids() -> dict[str, Any]:
        ids = store.get_selected_trash_ids()
        return {"count": len(ids), "node_ids": ids}

    @router.get("/groups")
    def api_groups(
        tier: str = Query(default="all"),
        status: str = Query(default="all"),
        sort: str = Query(default="savings"),
        q: str = Query(default=""),
        limit: int | None = Query(default=None, ge=1, le=5000),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        groups = store.get_groups(include_ignored=True)
        query_lower = q.strip().lower()

        filtered: list[dict[str, Any]] = []
        for g in groups:
            if status == "ignored":
                if not g["ignored"]:
                    continue
            elif status == "pending":
                if g["ignored"] or g["status"] != "pending":
                    continue
            elif status == "selected":
                if g["ignored"] or g["status"] != "selected":
                    continue
            else:
                if g["ignored"]:
                    continue

            if tier != "all" and g["tier"] != tier:
                continue

            if query_lower:
                matched = any(query_lower in str(it.get("name", "")).lower() for it in g["items"])
                if not matched:
                    continue

            filtered.append(g)

        if sort == "date":
            filtered.sort(key=lambda g: (g.get("day", ""), g["savings_bytes"]), reverse=True)
        elif sort == "dist":
            filtered.sort(
                key=lambda g: (TIER_ORDER.get(g["tier"], 9), g["max_dist"], -g["savings_bytes"])
            )
        else:
            filtered.sort(key=lambda g: (g["savings_bytes"], g.get("day", "")), reverse=True)

        total_count = len(filtered)
        page = filtered[offset : offset + limit] if limit is not None else filtered[offset:]
        return {"count": total_count, "groups": page}

    @router.post("/selections")
    def api_set_selections(payload: SelectionBatchRequest) -> dict[str, Any]:
        batch = [(it.node_id, it.selected, it.group_id) for it in payload.items]
        store.set_selections_batch(batch)
        return {"ok": True, "stats": store.compute_stats()}

    @router.post("/selections/bulk")
    def api_bulk_selections(payload: BulkSelectionRequest) -> dict[str, Any]:
        preset_handlers[payload.preset](payload)
        return {"ok": True, "stats": store.compute_stats()}

    @router.post("/groups/{group_id}/ignore")
    def api_ignore_group(group_id: str) -> dict[str, Any]:
        target = store.get_group(group_id)
        if not target:
            raise HTTPException(status_code=404, detail="Group not found.")
        node_ids = [it["node_id"] for it in target["items"]]
        pair_key = store.ignore_group(group_id, node_ids, reason="not_duplicate")
        return {"ok": True, "pair_key": pair_key, "stats": store.compute_stats()}

    @router.delete("/groups/{group_id}/ignore")
    def api_unignore_group(group_id: str) -> dict[str, Any]:
        target = store.get_group(group_id)
        if not target:
            raise HTTPException(status_code=404, detail="Group not found.")
        store.unignore_group(target["pair_key"])
        return {"ok": True, "stats": store.compute_stats()}

    @router.get("/export")
    def api_export() -> JSONResponse:
        selected_ids = store.get_selected_trash_ids()
        groups = store.get_groups(include_ignored=True)
        items_by_id: dict[str, dict[str, Any]] = {}
        for g in groups:
            for it in g["items"]:
                if it["node_id"] in selected_ids:
                    items_by_id[it["node_id"]] = {
                        "node_id": it["node_id"],
                        "name": it["name"],
                        "size": it["size"],
                        "date": it["date"],
                        "group_type": g["type"],
                        "tier": g["tier"],
                    }
        payload = {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "count": len(selected_ids),
            "node_ids": selected_ids,
            "items": list(items_by_id.values()),
        }
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": 'attachment; filename="to_trash.json"'},
        )

    return router
