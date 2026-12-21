"""Typer CLI entry point for `amazon-dedup`."""

from __future__ import annotations

import json
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

import typer
import uvicorn

from amazon_photos_dedup.auth import AuthError, load_cookies
from amazon_photos_dedup.client import SafeAmazonPhotos
from amazon_photos_dedup.scanner import get_workspace_paths, run_local_detection, run_scan
from amazon_photos_dedup.store import DedupStore, format_size
from amazon_photos_dedup.web.server import create_app

app = typer.Typer(
    name="amazon-dedup",
    help="Detetor seguro de fotos e vídeos duplicados no Amazon Photos (apenas Reciclagem + Restaurar).",
    no_args_is_help=True,
)


def _load_json_node_ids(json_path: Path) -> list[str]:
    if not json_path.exists():
        typer.secho(f"[ERRO] Ficheiro {json_path} não encontrado.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        node_ids = [str(x).strip() for x in data if str(x).strip()]
    elif isinstance(data, dict) and isinstance(data.get("node_ids"), list):
        node_ids = [str(x).strip() for x in data["node_ids"] if str(x).strip()]
    else:
        typer.secho(
            "[ERRO] Formato inválido em JSON. Esperada lista ou objeto com chave 'node_ids'.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    return list(dict.fromkeys(node_ids))


@app.command()
def scan(
    refresh: bool = typer.Option(False, "--refresh", help="Força nova leitura completa da biblioteca Amazon Photos."),
    phash_threshold: int = typer.Option(6, "--phash-threshold", min=0, max=32, help="Distância máxima de pHash para duplicados visuais."),
    include_videos: bool = typer.Option(False, "--include-videos", help="Inclui vídeos na análise de duplicados (MD5 e heurística)."),
    skip_visual: bool = typer.Option(False, "--skip-visual", help="Executa apenas deteção exata por MD5 (e vídeos se ativo)."),
    thumb_width: int = typer.Option(384, "--thumb-width", min=128, max=1200, help="Largura das miniaturas em píxeis."),
    offline: bool = typer.Option(False, "--offline", help="Executa apenas com dados locais (state.db / catalog.parquet / thumbnails)."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Pasta de dados (state.db, .env, thumbnails/)."),
) -> None:
    """Analisa a biblioteca de forma incremental e guarda resultados em state.db."""
    try:
        run_scan(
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
        typer.secho(f"[ERRO] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def serve(
    port: int = typer.Option(8765, "--port", min=1024, max=65535, help="Porta local para o servidor web."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Não abre automaticamente o browser."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Pasta de dados (state.db, .env, thumbnails/)."),
) -> None:
    """Inicia o servidor web local (apenas 127.0.0.1) para revisão visual interativa."""
    host = "127.0.0.1"
    url = f"http://{host}:{port}"
    fastapi_app = create_app(data_dir=data_dir)

    if not no_browser:
        def _open() -> None:
            time.sleep(0.8)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    typer.secho(f"[INFO] Servidor local a correr em {url} (Ctrl+C para terminar)", fg=typer.colors.CYAN)
    uvicorn.run(fastapi_app, host=host, port=port, log_level="warning")


@app.command()
def trash(
    dry_run: bool = typer.Option(False, "--dry-run", help="Simula a operação sem mover qualquer ficheiro."),
    from_json: Optional[Path] = typer.Option(None, "--from-json", help="Lê node_ids de um ficheiro to_trash.json em vez de state.db."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Pasta de dados (state.db, .env)."),
) -> None:
    """Move os itens selecionados para a Reciclagem do Amazon Photos (NUNCA elimina permanentemente)."""
    paths = get_workspace_paths(data_dir)
    store = DedupStore(paths["db"])

    if from_json is not None:
        node_ids = _load_json_node_ids(from_json)
        source_label = str(from_json)
    else:
        node_ids = store.get_selected_trash_ids()
        source_label = str(paths["db"])

    if not node_ids:
        typer.echo(f"[INFO] Nenhum item selecionado em {source_label}. Nada a fazer.")
        return

    total_bytes = sum(int((store.get_media_node(nid) or {}).get("size") or 0) for nid in node_ids)
    typer.echo(
        f"[INFO] {len(node_ids)} itens ({format_size(total_bytes)}) prontos para mover para a Reciclagem "
        f"(origem: {source_label})."
    )

    if dry_run:
        typer.echo(f"[DRY-RUN] Primeiros 10 IDs: {node_ids[:10]}")
        typer.echo("[DRY-RUN] Nenhuma alteração foi feita.")
        return

    confirm = typer.prompt(f"Escreve 'SIM' para mover {len(node_ids)} itens para a Reciclagem").strip()
    if confirm != "SIM":
        typer.secho("[CANCELADO] Operação cancelada. Nenhum ficheiro foi movido.", fg=typer.colors.YELLOW)
        return

    try:
        cookies = load_cookies(paths["env"])
    except AuthError as exc:
        typer.secho(f"[ERRO] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    ap = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
    typer.echo(f"[INFO] A mover {len(node_ids)} itens para a Reciclagem via ap.trash()...")
    responses = ap.move_to_trash(node_ids)

    run_id = store.record_audit_run(
        action="trash",
        node_ids=node_ids,
        total_bytes=total_bytes,
        status="completed",
        notes=f"cli source={source_label}",
    )
    store.mark_nodes_trashed(node_ids, trashed=True)
    store.set_selections_batch([(nid, False, "") for nid in node_ids])

    ok_batches = sum(1 for r in responses if getattr(r, "status_code", 0) in (200, 201, 202, 204))
    typer.secho(
        f"[CONCLUÍDO] Run ID: {run_id} | Lotes enviados: {len(responses)} (sucesso: {ok_batches}).",
        fg=typer.colors.GREEN,
    )
    typer.echo(f"Para reverter este lote: amazon-dedup restore {run_id}")


@app.command()
def restore(
    run_id: str = typer.Argument(..., help="ID do lote (run_id) registado em audit_log para restaurar."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Mostra o que seria restaurado sem alterar nada."),
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Pasta de dados (state.db, .env)."),
) -> None:
    """Restaura da Reciclagem todos os ficheiros movidos num lote anterior."""
    paths = get_workspace_paths(data_dir)
    store = DedupStore(paths["db"])
    run = store.get_audit_run(run_id)
    if not run:
        typer.secho(f"[ERRO] Run '{run_id}' não encontrado em state.db.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    node_ids = run["node_ids"]
    typer.echo(
        f"[INFO] Run {run_id}: {len(node_ids)} itens ({run['total_human']}), estado atual: {run['status']}."
    )
    if dry_run:
        typer.echo(f"[DRY-RUN] Primeiros 10 IDs a restaurar: {node_ids[:10]}")
        typer.echo("[DRY-RUN] Nenhuma alteração foi feita.")
        return

    confirm = typer.prompt(f"Escreve 'SIM' para restaurar {len(node_ids)} itens da Reciclagem").strip()
    if confirm != "SIM":
        typer.secho("[CANCELADO] Operação cancelada.", fg=typer.colors.YELLOW)
        return

    try:
        cookies = load_cookies(paths["env"])
    except AuthError as exc:
        typer.secho(f"[ERRO] {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    ap = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
    typer.echo(f"[INFO] A restaurar {len(node_ids)} itens via ap.restore()...")
    ap.restore_from_trash(node_ids)

    store.mark_audit_restored(run_id)
    store.mark_nodes_trashed(node_ids, trashed=False)
    store.record_audit_run(
        action="restore",
        node_ids=node_ids,
        total_bytes=int(run["total_bytes"]),
        status="completed",
        notes=f"Restaurado a partir de {run_id}",
    )
    typer.secho(f"[CONCLUÍDO] {len(node_ids)} itens restaurados da Reciclagem.", fg=typer.colors.GREEN)


@app.command()
def status(
    data_dir: Path = typer.Option(Path("."), "--data-dir", help="Pasta de dados (state.db)."),
) -> None:
    """Mostra estatísticas do catálogo, grupos por rever, espaço a poupar e histórico de runs."""
    paths = get_workspace_paths(data_dir)
    store = DedupStore(paths["db"])
    migrated = store.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])
    if migrated > 0:
        run_local_detection(store=store, thumb_dir=paths["thumbs"], include_videos=True)

    st = store.compute_stats()
    typer.secho("=== Amazon Photos Dedup — Estado ===", fg=typer.colors.CYAN, bold=True)
    typer.echo(f"Catálogo ativo:       {st['total_media']} itens ({st['total_photos']} fotos, {st['total_videos']} vídeos)")
    typer.echo(f"Último scan:          {st['last_scan_at'] or '—'}")
    typer.echo(f"Grupos ativos:        {st['groups_total']} (Por rever: {st['groups_pending']} | Selecionados: {st['groups_selected']} | Ignorados: {st['groups_ignored']})")
    tiers = st["groups_by_tier"]
    typer.echo(
        f"Por nível:            MD5={tiers['exact']} | pHash 0={tiers['identical']} | "
        f"Quase iguais 1-4={tiers['near']} | Diferentes 5+={tiers['different']} | Vídeos={tiers['video']}"
    )
    typer.echo(f"Poupança potencial:   {st['potential_savings_human']}")
    typer.echo(f"Selecionados atuais:  {st['selected_count']} itens ({st['selected_human']})")

    runs = store.list_audit_runs(limit=10)
    if runs:
        typer.secho("\n=== Histórico de Runs (audit_log) ===", fg=typer.colors.CYAN, bold=True)
        for r in runs:
            typer.echo(
                f"  {r['run_id']}  [{r['action'].upper():7s}]  {r['node_count']:4d} itens  "
                f"{r['total_human']:>9s}  ({r['status']})  {r['created_at']}"
            )
    else:
        typer.echo("\nHistórico de runs:    Nenhum lote movido para a Reciclagem até ao momento.")


if __name__ == "__main__":
    app()
