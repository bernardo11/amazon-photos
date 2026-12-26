"""Dedup scan pipeline built on top of shared core catalog synchronization."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable

from amazon_photos_toolkit.core.auth import load_cookies
from amazon_photos_toolkit.core.catalog import get_workspace_paths, sync_catalog
from amazon_photos_toolkit.core.client import MediaClient, SafeAmazonPhotos
from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.utils import utc_now_iso
from amazon_photos_toolkit.modules.dedup.detectors import DetectionResult, enrich_groups
from amazon_photos_toolkit.modules.dedup.detectors.exact import detect_exact_duplicates
from amazon_photos_toolkit.modules.dedup.detectors.videos import detect_video_duplicates
from amazon_photos_toolkit.modules.dedup.detectors.visual import (
    detect_visual_duplicates,
    get_visual_candidate_ids,
)
from amazon_photos_toolkit.modules.dedup.store import DedupStore

logger = logging.getLogger(__name__)


def run_local_detection(
    core_db: CoreStore,
    dedup_store: DedupStore,
    thumb_dir: Path,
    phash_threshold: int = 6,
    skip_visual: bool = False,
    include_videos: bool = True,
) -> list[dict[str, Any]]:
    """Run enabled duplicate detection strategies locally and persist enriched groups."""
    nodes = core_db.get_media_nodes(include_trashed=False)

    strategies: list[Callable[[], DetectionResult]] = [
        lambda: detect_exact_duplicates(nodes),
    ]
    if not skip_visual:
        strategies.append(
            lambda: detect_visual_duplicates(
                nodes,
                thumb_dir=thumb_dir,
                phash_threshold=phash_threshold,
            )
        )
    if include_videos:
        strategies.append(lambda: detect_video_duplicates(nodes))

    raw_groups: list[dict[str, Any]] = []
    for run_strategy in strategies:
        result = run_strategy()
        raw_groups.extend(result.groups)
        if result.feature_updates:
            core_db.update_visual_features(result.feature_updates)

    all_groups = enrich_groups(raw_groups)
    dedup_store.replace_groups(all_groups)
    core_db.set_meta("last_scan_at", utc_now_iso())
    core_db.set_meta("phash_threshold", str(phash_threshold))
    core_db.set_meta("include_videos", "1" if include_videos else "0")
    return all_groups


def run_dedup_scan(
    data_dir: Path | str,
    refresh: bool = False,
    phash_threshold: int = 6,
    include_videos: bool = False,
    skip_visual: bool = False,
    thumb_width: int = 384,
    offline: bool = False,
    client_factory: Callable[[], MediaClient] | None = None,
    log: Any = print,
) -> dict[str, Any]:
    """Execute an incremental duplicate scan using the shared core catalog."""
    paths = get_workspace_paths(data_dir)
    core_db, ap = sync_catalog(
        data_dir=data_dir,
        refresh=refresh,
        include_videos=include_videos,
        offline=offline,
        client_factory=client_factory,
        log=log,
    )
    dedup_store = DedupStore(core_db)

    nodes = core_db.get_media_nodes(include_trashed=False)
    log(f"[INFO] Active media items in catalog: {len(nodes)}")

    exact_res = detect_exact_duplicates(nodes)
    log(
        f"[OK] Exact duplicates (MD5): {len(exact_res.groups)} groups "
        f"({len(exact_res.matched_node_ids)} photos)."
    )

    if not offline:
        needed_ids: list[str] = list(exact_res.matched_node_ids)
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
                    if client_factory is not None:
                        ap = client_factory()
                    else:
                        cookies = load_cookies(paths["env"])
                        ap = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
                except Exception as exc:
                    logger.warning("Skipping download of %d thumbnails (no active session): %s", len(missing_ids), exc)
                    log(f"[WARN] No active session to download {len(missing_ids)} missing thumbnails: {exc}")
                    ap = None
            if ap is not None:
                log(f"[INFO] Downloading {len(missing_ids)} missing thumbnails ({thumb_width}px)...")
                asyncio.run(
                    ap.download_thumbnails(
                        missing_ids,
                        thumb_dir=paths["thumbs"],
                        thumb_width=thumb_width,
                    )
                )

    all_groups = run_local_detection(
        core_db=core_db,
        dedup_store=dedup_store,
        thumb_dir=paths["thumbs"],
        phash_threshold=phash_threshold,
        skip_visual=skip_visual,
        include_videos=include_videos,
    )
    stats = dedup_store.compute_stats()
    log(
        f"[DONE] {len(all_groups)} duplicate groups found "
        f"(potential savings: {stats['potential_savings_human']})."
    )
    return stats
