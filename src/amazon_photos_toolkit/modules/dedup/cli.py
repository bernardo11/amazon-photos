"""Typer CLI sub-application for the Dedup module (`amazon-photos dedup ...`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from amazon_photos_toolkit.core.auth import AuthError
from amazon_photos_toolkit.core.catalog import get_workspace_paths
from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.services import ConfirmationError, RecycleBinService
from amazon_photos_toolkit.core.utils import dedup_node_ids
from amazon_photos_toolkit.modules.dedup.scanner import run_dedup_scan, run_local_detection
from amazon_photos_toolkit.modules.dedup.store import DedupStore

dedup_app = typer.Typer(
    name="dedup",
    help="Duplicate photo & video detection (MD5, pHash + sharpness, videos).",
    no_args_is_help=True,
)


def _load_json_node_ids(json_path: Path) -> list[str]:
    if not json_path.exists():
        typer.secho(f"[ERROR] File {json_path} not found.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        node_ids = [str(x) for x in data]
    elif isinstance(data, dict) and isinstance(data.get("node_ids"), list):
        node_ids = [str(x) for x in data["node_ids"]]
    else:
        typer.secho(
            "[ERROR] Invalid JSON format. Expected a list or object with key 'node_ids'.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    return dedup_node_ids(node_ids)


@dedup_app.command()
def scan(
    refresh: bool = typer.Option(False, "--refresh", help="Force full catalog refresh from Amazon Photos."),
    phash_threshold: int = typer.Option(6, "--phash-threshold", min=0, max=32, help="Max pHash distance for visual duplicates."),
    include_videos: bool = typer.Option(False, "--include-videos", help="Include videos in duplicate detection."),
    skip_visual: bool = typer.Option(False, "--skip-visual", help="Run only exact MD5 detection (and videos if enabled)."),
    thumb_width: int = typer.Option(384, "--thumb-width", min=128, max=1200, help="Thumbnail width in pixels."),
    offline: bool = typer.Option(False, "--offline", help="Run strictly on local state.db / catalog.parquet / thumbnails."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db, .env, thumbnails/)."),
) -> None:
    """Incrementally scan the library for duplicates and persist results in state.db."""
    try:
        run_dedup_scan(
            data_dir=data_dir,
            refresh=refresh,
            phash_threshold=phash_threshold,
            include_videos=include_videos,
            skip_visual=skip_visual,
            thumb_width=thumb_width,
            offline=offline,
            log=typer.echo,
        )
    except AuthError as exc:
        typer.secho(f"[ERROR] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


@dedup_app.command()
def trash(
    dry_run: bool = typer.Option(False, "--dry-run", help="Simulate without moving any files."),
    from_json: Optional[Path] = typer.Option(None, "--from-json", help="Read node_ids from a to_trash.json file instead of state.db."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db, .env)."),
) -> None:
    """Move selected duplicates to the Amazon Photos Recycle Bin (NEVER permanently deletes)."""
    from amazon_photos_toolkit.modules import build_default_registry

    paths = get_workspace_paths(data_dir)
    core_db = CoreStore(paths["db"])
    dedup_store = DedupStore(core_db)
    registry = build_default_registry()
    ctx = AppContext(paths=paths, core_db=core_db)
    service = RecycleBinService(ctx=ctx, registry=registry)

    if from_json is not None:
        node_ids = _load_json_node_ids(from_json)
        source_label = str(from_json)
    else:
        node_ids = dedup_store.get_selected_trash_ids()
        source_label = str(paths["db"])

    if not node_ids:
        typer.echo(f"[INFO] No selected items in {source_label}. Nothing to do.")
        return

    preview = service.trash(node_ids, module_id="dedup", dry_run=True)
    typer.echo(
        f"[INFO] {preview['count']} items ({preview['total_human']}) ready to move to Recycle Bin "
        f"(source: {source_label})."
    )

    if dry_run:
        typer.echo(f"[DRY-RUN] First 10 IDs: {preview['node_ids_preview']}")
        typer.echo("[DRY-RUN] No changes made.")
        return

    confirm = typer.prompt(f"Type 'SIM' to move {preview['count']} items to the Recycle Bin").strip()
    try:
        res = service.trash(
            node_ids,
            module_id="dedup",
            confirm=confirm,
            dry_run=False,
            notes=f"cli source={source_label}",
        )
    except ConfirmationError:
        typer.secho("[CANCELLED] Operation cancelled. No files were moved.", fg=typer.colors.YELLOW)
        return
    except AuthError as exc:
        typer.secho(f"[ERROR] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    responses = res.get("responses") or []
    ok_batches = sum(1 for r in responses if getattr(r, "status_code", 0) in (200, 201, 202, 204))
    typer.secho(
        f"[DONE] Run ID: {res['run_id']} | Batches sent: {len(responses)} (succeeded: {ok_batches}).",
        fg=typer.colors.GREEN,
    )
    typer.echo(f"To revert this batch: amazon-photos restore {res['run_id']}")


@dedup_app.command()
def status(
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db)."),
) -> None:
    """Show duplicate detection summary and selected savings."""
    paths = get_workspace_paths(data_dir)
    core_db = CoreStore(paths["db"])
    dedup_store = DedupStore(core_db)
    migrated = core_db.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])
    if migrated > 0:
        run_local_detection(core_db=core_db, dedup_store=dedup_store, thumb_dir=paths["thumbs"], include_videos=True)

    st = dedup_store.compute_stats()
    typer.secho("=== Dedup Module — Status ===", fg=typer.colors.CYAN, bold=True)
    typer.echo(f"Active catalog:      {st['total_media']} items ({st['total_photos']} photos, {st['total_videos']} videos)")
    typer.echo(f"Last scan:           {st['last_scan_at'] or '—'}")
    typer.echo(f"Active groups:       {st['groups_total']} (Pending: {st['groups_pending']} | Selected: {st['groups_selected']} | Ignored: {st['groups_ignored']})")
    tiers = st["groups_by_tier"]
    typer.echo(
        f"By tier:             MD5={tiers['exact']} | pHash 0={tiers['identical']} | "
        f"Near 1-4={tiers['near']} | Different 5+={tiers['different']} | Videos={tiers['video']}"
    )
    typer.echo(f"Potential savings:   {st['potential_savings_human']}")
    typer.echo(f"Currently selected:  {st['selected_count']} items ({st['selected_human']})")
