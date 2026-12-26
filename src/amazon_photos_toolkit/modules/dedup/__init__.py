"""Dedup Module — exact MD5, visual pHash + sharpness, and video duplicate detection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from fastapi import APIRouter

from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.registry import BaseModule
from amazon_photos_toolkit.modules.dedup.cli import dedup_app
from amazon_photos_toolkit.modules.dedup.router import create_dedup_router
from amazon_photos_toolkit.modules.dedup.scanner import run_local_detection
from amazon_photos_toolkit.modules.dedup.store import DedupStore

DEDUP_STATIC_DIR = Path(__file__).resolve().parent / "static"


class DedupModule(BaseModule):
    """Module #1: Duplicate Photo & Video Finder."""

    id = "dedup"
    name = "Duplicate Finder"
    name_pt = "Duplicados"
    description = "Detect exact MD5, visually similar (pHash + sharpness), and duplicate videos."
    description_pt = "Deteta duplicados exatos (MD5), visuais (pHash + nitidez) e vídeos repetidos."
    icon = "◈"
    order = 10

    def init_db(self, core_db: CoreStore) -> None:
        DedupStore(core_db)

    def on_startup(self, ctx: AppContext) -> None:
        dedup_store = DedupStore(ctx.core_db)
        if ctx.core_db.count_media() > 0 and not dedup_store.get_groups(include_ignored=True):
            run_local_detection(
                core_db=ctx.core_db,
                dedup_store=dedup_store,
                thumb_dir=ctx.paths["thumbs"],
                phash_threshold=int(ctx.core_db.get_meta("phash_threshold", "6") or "6"),
                include_videos=True,
            )

    def on_nodes_trashed(self, ctx: AppContext, node_ids: list[str]) -> None:
        dedup_store = DedupStore(ctx.core_db)
        dedup_store.set_selections_batch([(nid, False, "") for nid in node_ids])

    def get_router(self, ctx: AppContext) -> APIRouter:
        return create_dedup_router(ctx)

    def get_static_dir(self) -> Path | None:
        return DEDUP_STATIC_DIR

    def get_cli(self) -> typer.Typer | None:
        return dedup_app

    def get_summary(self, ctx: AppContext) -> dict[str, Any]:
        st = DedupStore(ctx.core_db).compute_stats()
        return {
            "groups_total": st["groups_total"],
            "groups_pending": st["groups_pending"],
            "selected_count": st["selected_count"],
            "selected_human": st["selected_human"],
            "potential_savings_human": st["potential_savings_human"],
        }
