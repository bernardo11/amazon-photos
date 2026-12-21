"""FastAPI local review server bound strictly to 127.0.0.1."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from amazon_photos_dedup.auth import load_cookies
from amazon_photos_dedup.client import SafeAmazonPhotos
from amazon_photos_dedup.scanner import get_workspace_paths, run_local_detection
from amazon_photos_dedup.store import DedupStore, format_size

STATIC_DIR = Path(__file__).resolve().parent / "static"


class SelectionUpdate(BaseModel):
    node_id: str
    selected: bool
    group_id: str = ""


class SelectionBatchRequest(BaseModel):
    items: list[SelectionUpdate]


class BulkSelectionRequest(BaseModel):
    preset: str  # "safe" | "all" | "clear" | "keep_only"
    group_id: str = ""
    keep_node_id: str = ""


class ConfirmActionRequest(BaseModel):
    confirm: str = ""
    dry_run: bool = False


def create_app(
    data_dir: Path | str = ".",
    client_factory: Callable[[], Any] | None = None,
) -> FastAPI:
    """Create the local FastAPI application for visual duplicate review."""
    paths = get_workspace_paths(Path(data_dir))
    store = DedupStore(paths["db"])

    # Auto-migrate legacy catalog.parquet if DB is empty
    migrated = store.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])
    if migrated > 0 or (store.count_media() > 0 and not store.get_groups(include_ignored=True)):
        run_local_detection(
            store=store,
            thumb_dir=paths["thumbs"],
            phash_threshold=int(store.get_meta("phash_threshold", "6") or "6"),
            include_videos=True,
        )

    app = FastAPI(title="Amazon Photos Dedup", version="0.1.0")
    app.state.store = store
    app.state.paths = paths
    app.state._ap_client = None

    def get_ap_client() -> Any:
        if client_factory is not None:
            return client_factory()
        if app.state._ap_client is None:
            cookies = load_cookies(paths["env"])
            app.state._ap_client = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
        return app.state._ap_client

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="UI assets not found")
        return FileResponse(index_path)

    @app.get("/api/stats")
    def api_stats() -> dict[str, Any]:
        return store.compute_stats()

    @app.get("/api/groups")
    def api_groups(
        tier: str = Query(default="all"),
        status: str = Query(default="all"),
        sort: str = Query(default="savings"),
        q: str = Query(default=""),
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
                # Default "all" hides ignored unless explicitly requested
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
            tier_order = {"exact": 0, "identical": 1, "near": 2, "different": 3, "video": 4}
            filtered.sort(
                key=lambda g: (tier_order.get(g["tier"], 9), g["max_dist"], -g["savings_bytes"])
            )
        else:
            # Default: highest space saved first
            filtered.sort(key=lambda g: (g["savings_bytes"], g.get("day", "")), reverse=True)

        return {"count": len(filtered), "groups": filtered}

    @app.post("/api/selections")
    def api_set_selections(payload: SelectionBatchRequest) -> dict[str, Any]:
        batch = [(it.node_id, it.selected, it.group_id) for it in payload.items]
        store.set_selections_batch(batch)
        return {"ok": True, "stats": store.compute_stats()}

    @app.post("/api/selections/bulk")
    def api_bulk_selections(payload: BulkSelectionRequest) -> dict[str, Any]:
        preset = payload.preset
        groups = store.get_groups(include_ignored=False)

        if preset == "clear":
            store.clear_selections()
        elif preset == "safe":
            batch = []
            for g in groups:
                if g["tier"] in ("exact", "identical"):
                    for it in g["items"]:
                        if it.get("suggested_remove"):
                            batch.append((it["node_id"], True, g["group_id"]))
            store.set_selections_batch(batch)
        elif preset == "all":
            batch = []
            for g in groups:
                for it in g["items"]:
                    if it.get("suggested_remove"):
                        batch.append((it["node_id"], True, g["group_id"]))
            store.set_selections_batch(batch)
        elif preset == "keep_only":
            target = next((g for g in groups if g["group_id"] == payload.group_id), None)
            if not target:
                raise HTTPException(status_code=404, detail="Grupo não encontrado.")
            batch = [
                (it["node_id"], it["node_id"] != payload.keep_node_id, target["group_id"])
                for it in target["items"]
            ]
            store.set_selections_batch(batch)
        else:
            raise HTTPException(status_code=400, detail=f"Preset desconhecido: {preset}")

        return {"ok": True, "stats": store.compute_stats()}

    @app.post("/api/groups/{group_id}/ignore")
    def api_ignore_group(group_id: str) -> dict[str, Any]:
        groups = store.get_groups(include_ignored=True)
        target = next((g for g in groups if g["group_id"] == group_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Grupo não encontrado.")
        node_ids = [it["node_id"] for it in target["items"]]
        pair_key = store.ignore_group(group_id, node_ids, reason="not_duplicate")
        return {"ok": True, "pair_key": pair_key, "stats": store.compute_stats()}

    @app.delete("/api/groups/{group_id}/ignore")
    def api_unignore_group(group_id: str) -> dict[str, Any]:
        groups = store.get_groups(include_ignored=True)
        target = next((g for g in groups if g["group_id"] == group_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Grupo não encontrado.")
        store.unignore_group(target["pair_key"])
        return {"ok": True, "stats": store.compute_stats()}

    @app.get("/api/thumb/{node_id}")
    async def api_thumbnail(node_id: str, width: int = Query(default=384, ge=64, le=2400)) -> FileResponse:
        # Sanitize node_id to prevent path traversal
        if "/" in node_id or "\\" in node_id or ".." in node_id:
            raise HTTPException(status_code=400, detail="node_id inválido.")

        base_thumb = paths["thumbs"] / f"{node_id}.jpg"

        if width > 384:
            hd_path = paths["thumbs_hd"] / f"{node_id}_{width}.jpg"
            if hd_path.exists() and hd_path.stat().st_size > 0:
                return FileResponse(hd_path, media_type="image/jpeg")
            # Try on-demand HD download if session is active; fallback to 384px if offline
            try:
                ap = get_ap_client()
                downloaded = await ap.download_single_thumbnail(node_id, hd_path, width=width)
                if downloaded and downloaded.exists():
                    return FileResponse(downloaded, media_type="image/jpeg")
            except Exception:
                pass

        if base_thumb.exists() and base_thumb.stat().st_size > 0:
            return FileResponse(base_thumb, media_type="image/jpeg")

        # Try fetching base thumbnail on-demand if missing locally
        try:
            ap = get_ap_client()
            downloaded = await ap.download_single_thumbnail(node_id, base_thumb, width=384)
            if downloaded and downloaded.exists():
                return FileResponse(downloaded, media_type="image/jpeg")
        except Exception:
            pass

        raise HTTPException(status_code=404, detail="Miniatura não disponível localmente.")

    @app.get("/api/export")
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

    @app.post("/api/trash")
    def api_trash(payload: ConfirmActionRequest) -> dict[str, Any]:
        selected_ids = store.get_selected_trash_ids()
        if not selected_ids:
            raise HTTPException(status_code=400, detail="Nenhum item selecionado para a Reciclagem.")

        total_bytes = sum(
            int((store.get_media_node(nid) or {}).get("size") or 0) for nid in selected_ids
        )

        if payload.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "count": len(selected_ids),
                "total_bytes": total_bytes,
                "total_human": format_size(total_bytes),
                "node_ids_preview": selected_ids[:10],
            }

        if payload.confirm.strip() != "SIM":
            raise HTTPException(
                status_code=400,
                detail="Confirmação inválida. Escreve 'SIM' para mover os ficheiros para a Reciclagem.",
            )

        try:
            ap = get_ap_client()
            responses = ap.move_to_trash(selected_ids)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Erro ao comunicar com Amazon Photos: {exc}") from exc

        run_id = store.record_audit_run(
            action="trash",
            node_ids=selected_ids,
            total_bytes=total_bytes,
            status="completed",
            notes=f"batches={len(responses) if isinstance(responses, list) else 1}",
        )
        store.mark_nodes_trashed(selected_ids, trashed=True)
        store.set_selections_batch([(nid, False, "") for nid in selected_ids])

        return {
            "ok": True,
            "dry_run": False,
            "run_id": run_id,
            "count": len(selected_ids),
            "total_bytes": total_bytes,
            "total_human": format_size(total_bytes),
            "stats": store.compute_stats(),
        }

    @app.get("/api/audit")
    def api_audit() -> dict[str, Any]:
        return {"runs": store.list_audit_runs()}

    @app.post("/api/restore/{run_id}")
    def api_restore(run_id: str, payload: ConfirmActionRequest) -> dict[str, Any]:
        run = store.get_audit_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' não encontrado no histórico.")

        node_ids = run["node_ids"]
        if payload.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "run_id": run_id,
                "count": len(node_ids),
                "total_human": run["total_human"],
            }

        if payload.confirm.strip() != "SIM":
            raise HTTPException(
                status_code=400,
                detail="Confirmação inválida. Escreve 'SIM' para restaurar da Reciclagem.",
            )

        try:
            ap = get_ap_client()
            ap.restore_from_trash(node_ids)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Erro ao restaurar no Amazon Photos: {exc}") from exc

        store.mark_audit_restored(run_id)
        store.mark_nodes_trashed(node_ids, trashed=False)
        store.record_audit_run(
            action="restore",
            node_ids=node_ids,
            total_bytes=int(run["total_bytes"]),
            status="completed",
            notes=f"Restaurado a partir de {run_id}",
        )

        return {
            "ok": True,
            "dry_run": False,
            "run_id": run_id,
            "restored_count": len(node_ids),
            "stats": store.compute_stats(),
        }

    return app
