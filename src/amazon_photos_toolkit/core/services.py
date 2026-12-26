"""Centralized domain services shared by CLI commands and FastAPI routes."""

from __future__ import annotations

from typing import Any

from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.registry import ModuleRegistry
from amazon_photos_toolkit.core.utils import dedup_node_ids, format_size


class ConfirmationError(ValueError):
    """Raised when explicit 'SIM' confirmation is missing or invalid."""


class NotFoundError(LookupError):
    """Raised when a requested audit run or entity does not exist."""


def _evaluate_batch_responses(responses: Any) -> tuple[str, int, int]:
    """Inspect upstream batch responses and return `(status, ok_count, total_count)`."""
    if not isinstance(responses, list) or not responses:
        return "completed", 1, 1
    total = len(responses)
    ok = 0
    for r in responses:
        code = r.get("status_code", 200) if isinstance(r, dict) else getattr(r, "status_code", 200)
        if code in (200, 201, 202, 204):
            ok += 1
    if ok == 0:
        return "failed", ok, total
    if ok < total:
        return "partial", ok, total
    return "completed", ok, total


class RecycleBinService:
    """
    Single source of truth for safe Recycle Bin (`ap.trash`) and `ap.restore` workflows.

    Used by both FastAPI routes and Typer CLI commands so confirmation rules,
    dry-run behavior, audit logging, and module hooks never drift.
    """

    def __init__(self, ctx: AppContext, registry: ModuleRegistry) -> None:
        self.ctx = ctx
        self.registry = registry

    def _validate_known_nodes(self, clean_ids: list[str]) -> None:
        """Ensure submitted node IDs exist in the local catalog when catalog is populated."""
        if self.ctx.core_db.count_media(include_trashed=True) == 0:
            return
        missing = [nid for nid in clean_ids if self.ctx.core_db.get_media_node(nid) is None]
        if missing:
            raise ValueError(f"Unknown media node_ids rejected: {len(missing)} item(s) not in catalog.")

    def trash(
        self,
        node_ids: list[str],
        *,
        module_id: str = "core",
        confirm: str = "",
        dry_run: bool = False,
        notes: str = "",
    ) -> dict[str, Any]:
        clean_ids = dedup_node_ids(node_ids)
        if not clean_ids:
            raise ValueError("No items selected to move to Recycle Bin.")

        self._validate_known_nodes(clean_ids)
        total_bytes = self.ctx.core_db.sum_media_bytes(clean_ids)
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "count": len(clean_ids),
                "total_bytes": total_bytes,
                "total_human": format_size(total_bytes),
                "node_ids_preview": clean_ids[:10],
            }

        if confirm.strip() != "SIM":
            raise ConfirmationError(
                "Invalid confirmation. Type 'SIM' to move files to the Recycle Bin."
            )

        ap = self.ctx.get_client()
        responses = ap.move_to_trash(clean_ids)
        status, ok_batches, total_batches = _evaluate_batch_responses(responses)
        if status == "failed":
            raise RuntimeError("All Amazon Photos trash batches failed; local state was not modified.")

        batch_note = f"batches={ok_batches}/{total_batches}"
        full_notes = f"{notes} {batch_note}".strip()
        run_id = self.ctx.core_db.record_audit_run(
            action="trash",
            node_ids=clean_ids,
            total_bytes=total_bytes,
            status=status,
            module_id=module_id,
            notes=full_notes,
        )
        self.ctx.core_db.mark_nodes_trashed(clean_ids, trashed=True)

        for mod in self.registry.all():
            mod.on_nodes_trashed(self.ctx, clean_ids)

        return {
            "ok": True,
            "dry_run": False,
            "status": status,
            "run_id": run_id,
            "count": len(clean_ids),
            "total_bytes": total_bytes,
            "total_human": format_size(total_bytes),
            "responses": responses,
            "core_stats": self.ctx.core_db.compute_core_stats(),
        }

    def restore(
        self,
        run_id: str,
        *,
        confirm: str = "",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        run = self.ctx.core_db.get_audit_run(run_id)
        if not run:
            raise NotFoundError(f"Run '{run_id}' not found in audit history.")

        node_ids = run["node_ids"]
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "run_id": run_id,
                "module_id": run.get("module_id", "core"),
                "status": run.get("status", ""),
                "count": len(node_ids),
                "total_human": run["total_human"],
                "node_ids_preview": node_ids[:10],
            }

        if confirm.strip() != "SIM":
            raise ConfirmationError(
                "Invalid confirmation. Type 'SIM' to restore from Recycle Bin."
            )

        ap = self.ctx.get_client()
        ap.restore_from_trash(node_ids)

        self.ctx.core_db.mark_audit_restored(run_id)
        self.ctx.core_db.mark_nodes_trashed(node_ids, trashed=False)
        self.ctx.core_db.record_audit_run(
            action="restore",
            node_ids=node_ids,
            total_bytes=int(run["total_bytes"]),
            status="completed",
            module_id=run.get("module_id", "core"),
            notes=f"Restored from {run_id}",
        )

        return {
            "ok": True,
            "dry_run": False,
            "run_id": run_id,
            "restored_count": len(node_ids),
            "core_stats": self.ctx.core_db.compute_core_stats(),
        }
