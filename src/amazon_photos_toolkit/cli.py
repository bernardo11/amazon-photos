"""Root Typer CLI for `amazon-photos` (multi-utility) and `amazon-dedup` (backwards-compatible alias)."""

from __future__ import annotations

import threading
import time
import webbrowser
from pathlib import Path

import typer
import uvicorn

from amazon_photos_toolkit.core.auth import AuthError
from amazon_photos_toolkit.core.catalog import get_workspace_paths, sync_catalog
from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.services import (
    ConfirmationError,
    NotFoundError,
    RecycleBinService,
)
from amazon_photos_toolkit.core.web import create_app
from amazon_photos_toolkit.modules import build_default_registry
from amazon_photos_toolkit.modules.dedup.cli import scan as dedup_scan_cmd
from amazon_photos_toolkit.modules.dedup.cli import status as dedup_status_cmd
from amazon_photos_toolkit.modules.dedup.cli import trash as dedup_trash_cmd

app = typer.Typer(
    name="amazon-photos",
    help="Amazon Photos Toolkit — modular local-first utilities (Recycle Bin + Restore only).",
    no_args_is_help=True,
)


@app.command()
def sync(
    refresh: bool = typer.Option(False, "--refresh", help="Force full catalog refresh from Amazon Photos."),
    include_videos: bool = typer.Option(True, "--include-videos/--no-videos", help="Include videos in catalog sync."),
    offline: bool = typer.Option(False, "--offline", help="Import local catalog.parquet only without calling Amazon."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db, .env, thumbnails/)."),
) -> None:
    """Synchronize the shared local media catalog (state.db) used by all toolkit modules."""
    try:
        core_db, _ = sync_catalog(
            data_dir=data_dir,
            refresh=refresh,
            include_videos=include_videos,
            offline=offline,
            log=typer.echo,
        )
        st = core_db.compute_core_stats()
        typer.secho(
            f"[DONE] Active catalog: {st['total_media']} items "
            f"({st['total_photos']} photos, {st['total_videos']} videos, {st['total_human']}).",
            fg=typer.colors.GREEN,
        )
    except AuthError as exc:
        typer.secho(f"[ERROR] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def serve(
    port: int = typer.Option(8765, "--port", min=1024, max=65535, help="Local port for the web server."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not automatically open the browser."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db, .env, thumbnails/)."),
) -> None:
    """Launch the modular local web UI (bound strictly to 127.0.0.1)."""
    host = "127.0.0.1"
    url = f"http://{host}:{port}"
    fastapi_app = create_app(data_dir=data_dir)

    if not no_browser:
        def _open() -> None:
            time.sleep(0.8)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    typer.secho(f"[INFO] Amazon Photos Toolkit running at {url} (Ctrl+C to stop)", fg=typer.colors.CYAN)
    uvicorn.run(fastapi_app, host=host, port=port, log_level="warning")


@app.command()
def restore(
    run_id: str = typer.Argument(..., help="Audit run_id to restore from the Recycle Bin."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview without restoring anything."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db, .env)."),
) -> None:
    """Restore all files moved to the Recycle Bin in a previous audit run."""
    paths = get_workspace_paths(data_dir)
    core_db = CoreStore(paths["db"])
    registry = build_default_registry()
    ctx = AppContext(paths=paths, core_db=core_db)
    service = RecycleBinService(ctx=ctx, registry=registry)

    try:
        preview = service.restore(run_id, dry_run=True)
    except NotFoundError as exc:
        typer.secho(f"[ERROR] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(
        f"[INFO] Run {run_id} ({preview['module_id']}): "
        f"{preview['count']} items ({preview['total_human']}), status: {preview['status']}."
    )
    if dry_run:
        typer.echo(f"[DRY-RUN] First 10 IDs to restore: {preview['node_ids_preview']}")
        typer.echo("[DRY-RUN] No changes made.")
        return

    confirm = typer.prompt(f"Type 'SIM' to restore {preview['count']} items from the Recycle Bin").strip()
    try:
        res = service.restore(run_id, confirm=confirm, dry_run=False)
    except ConfirmationError:
        typer.secho("[CANCELLED] Operation cancelled.", fg=typer.colors.YELLOW)
        return
    except AuthError as exc:
        typer.secho(f"[ERROR] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    typer.secho(f"[DONE] Restored {res['restored_count']} items from Recycle Bin.", fg=typer.colors.GREEN)


@app.command()
def status(
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Data directory (state.db)."),
) -> None:
    """Show shared catalog statistics, all registered module summaries, and audit history."""
    paths = get_workspace_paths(data_dir)
    core_db = CoreStore(paths["db"])
    core_db.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])
    registry = build_default_registry()
    ctx = AppContext(paths=paths, core_db=core_db)

    for mod in registry.all():
        mod.init_db(core_db)
        mod.on_startup(ctx)

    st = core_db.compute_core_stats()
    typer.secho("=== Amazon Photos Toolkit — Status ===", fg=typer.colors.CYAN, bold=True)
    typer.echo(
        f"Active catalog:      {st['total_media']} items "
        f"({st['total_photos']} photos, {st['total_videos']} videos, {st['total_human']})"
    )
    typer.echo(f"Last sync:           {st['last_sync_at'] or '—'}")

    typer.secho("\n=== Installed Modules ===", fg=typer.colors.CYAN, bold=True)
    for mod in registry.all():
        summary = mod.get_summary(ctx)
        summary_str = ", ".join(f"{k}={v}" for k, v in summary.items()) if summary else "ready"
        typer.echo(f"  {mod.icon} {mod.id:12s} — {mod.name} ({summary_str})")

    runs = core_db.list_audit_runs(limit=10)
    if runs:
        typer.secho("\n=== Audit History (audit_log) ===", fg=typer.colors.CYAN, bold=True)
        for r in runs:
            typer.echo(
                f"  {r['run_id']}  [{r.get('module_id', 'core'):6s}]  [{r['action'].upper():7s}]  "
                f"{r['node_count']:4d} items  {r['total_human']:>9s}  ({r['status']})  {r['created_at']}"
            )
    else:
        typer.echo("\nAudit history:       No Recycle Bin batches recorded yet.")


for _mod in build_default_registry().all():
    _sub = _mod.get_cli()
    if _sub is not None:
        app.add_typer(_sub, name=_mod.id)


dedup_compat_app = typer.Typer(
    name="amazon-dedup",
    help="Backwards-compatible shortcut for the Amazon Photos Dedup module.",
    no_args_is_help=True,
)
dedup_compat_app.command(name="scan")(dedup_scan_cmd)
dedup_compat_app.command(name="serve")(serve)
dedup_compat_app.command(name="trash")(dedup_trash_cmd)
dedup_compat_app.command(name="restore")(restore)
dedup_compat_app.command(name="status")(dedup_status_cmd)


if __name__ == "__main__":
    app()
