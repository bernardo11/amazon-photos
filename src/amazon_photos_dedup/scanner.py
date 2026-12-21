"""Scan orchestration combining local SQLite cache, legacy parquet migration, and Amazon Photos API."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from amazon_photos_dedup.auth import load_cookies
from amazon_photos_dedup.client import SafeAmazonPhotos
from amazon_photos_dedup.detectors import enrich_groups
from amazon_photos_dedup.detectors.exact import find_exact_duplicates
from amazon_photos_dedup.detectors.videos import find_video_duplicates
from amazon_photos_dedup.detectors.visual import find_visual_duplicates, get_visual_candidate_ids
from amazon_photos_dedup.store import DedupStore, utc_now_iso


def get_workspace_paths(data_dir: Path) -> dict[str, Path]:
    base = data_dir.resolve()
    return {
        "base": base,
        "env": base / ".env",
        "db": base / "state.db",
        "parquet": base / "catalog.parquet",
        "thumbs": base / "thumbnails",
        "thumbs_hd": base / "thumbnails_hd",
    }


def run_local_detection(
    store: DedupStore,
    thumb_dir: Path,
    phash_threshold: int = 6,
    skip_visual: bool = False,
    include_videos: bool = True,
) -> list[dict[str, Any]]:
    """Run exact, visual (using cached thumbnails/hashes), and optional video detection locally."""
    nodes = store.get_media_nodes(include_trashed=False)
    exact_groups, _ = find_exact_duplicates(nodes)

    visual_groups: list[dict[str, Any]] = []
    if not skip_visual:
        visual_groups, feature_updates = find_visual_duplicates(
            nodes,
            thumb_dir=thumb_dir,
            phash_threshold=phash_threshold,
        )
        if feature_updates:
            store.update_visual_features(feature_updates)

    video_groups: list[dict[str, Any]] = []
    if include_videos:
        video_groups = find_video_duplicates(nodes)

    all_groups = enrich_groups(exact_groups + visual_groups + video_groups)
    store.replace_groups(all_groups)
    store.set_meta("last_scan_at", utc_now_iso())
    store.set_meta("phash_threshold", str(phash_threshold))
    store.set_meta("include_videos", "1" if include_videos else "0")
    return all_groups


def run_scan(
    data_dir: Path,
    refresh: bool = False,
    phash_threshold: int = 6,
    include_videos: bool = False,
    skip_visual: bool = False,
    thumb_width: int = 384,
    offline: bool = False,
    log: Any = print,
) -> dict[str, Any]:
    """
    Execute an incremental duplicate scan.

    - Automatically migrates existing `catalog.parquet` + `thumbnails/` if present.
    - Fetches from Amazon Photos when `--refresh` is passed or when no local catalog exists.
    - Downloads only missing thumbnails for exact/visual candidates.
    - Reuses cached `phash` and `sharpness_score` in `state.db`.
    """
    paths = get_workspace_paths(data_dir)
    store = DedupStore(paths["db"])

    migrated = store.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])
    if migrated > 0:
        log(f"[MIGRAÇÃO] Importados {migrated} registos do catalog.parquet existente para state.db.")

    ap: SafeAmazonPhotos | None = None
    need_remote = refresh or store.count_media(include_trashed=True) == 0

    if need_remote and not offline:
        cookies = load_cookies(paths["env"])
        log("[INFO] A autenticar no Amazon Photos...")
        ap = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
        log("[INFO] A obter catálogo da biblioteca Amazon Photos...")
        df = ap.fetch_catalog(include_videos=include_videos)
        if not df.empty:
            df.to_parquet(paths["parquet"], index=False)
            upserted = store.upsert_catalog_df(df, thumb_dir=paths["thumbs"])
            log(f"[OK] Catálogo atualizado em state.db ({upserted} itens).")
        else:
            log("[AVISO] Nenhum item devolvido pela API.")

    nodes = store.get_media_nodes(include_trashed=False)
    log(f"[INFO] Total de itens ativos no catálogo: {len(nodes)}")

    exact_groups, exact_ids = find_exact_duplicates(nodes)
    log(f"[OK] Duplicados exatos (MD5): {len(exact_groups)} grupos ({len(exact_ids)} fotos).")

    # Determine missing thumbnails that need downloading (when online)
    if not offline:
        needed_ids: list[str] = list(exact_ids)
        if not skip_visual:
            _, candidate_ids = get_visual_candidate_ids(nodes)
            needed_ids.extend(candidate_ids)

        missing_ids = [
            nid
            for nid in dict.fromkeys(needed_ids)
            if not (paths["thumbs"] / f"{nid}.jpg").exists()
        ]
        if missing_ids:
            if ap is None:
                try:
                    cookies = load_cookies(paths["env"])
                    ap = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
                except Exception as exc:
                    log(f"[AVISO] Sem sessão ativa para descarregar {len(missing_ids)} miniaturas em falta: {exc}")
                    ap = None
            if ap is not None:
                log(f"[INFO] A descarregar {len(missing_ids)} miniaturas em falta ({thumb_width}px)...")
                asyncio.run(
                    ap.download_thumbnails(
                        missing_ids,
                        thumb_dir=paths["thumbs"],
                        thumb_width=thumb_width,
                    )
                )

    all_groups = run_local_detection(
        store=store,
        thumb_dir=paths["thumbs"],
        phash_threshold=phash_threshold,
        skip_visual=skip_visual,
        include_videos=include_videos,
    )
    stats = store.compute_stats()
    log(
        f"[CONCLUÍDO] {len(all_groups)} grupos detetados "
        f"(poupança potencial: {stats['potential_savings_human']})."
    )
    return stats
