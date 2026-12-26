"""Shared workspace path resolution and incremental catalog synchronization."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from amazon_photos_toolkit.core.auth import load_cookies
from amazon_photos_toolkit.core.client import MediaClient, SafeAmazonPhotos
from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.utils import utc_now_iso

logger = logging.getLogger(__name__)


def get_workspace_paths(data_dir: Path | str) -> dict[str, Path]:
    base = Path(data_dir).resolve()
    return {
        "base": base,
        "env": base / ".env",
        "db": base / "state.db",
        "parquet": base / "catalog.parquet",
        "thumbs": base / "thumbnails",
        "thumbs_hd": base / "thumbnails_hd",
    }


def sync_catalog(
    data_dir: Path | str,
    refresh: bool = False,
    include_videos: bool = True,
    offline: bool = False,
    client_factory: Callable[[], MediaClient] | None = None,
    log: Any = print,
) -> tuple[CoreStore, MediaClient | None]:
    """
    Synchronize the shared local media catalog (`media_nodes`) in `state.db`.

    - Automatically migrates legacy `catalog.parquet` + `thumbnails/` if present.
    - Fetches from Amazon Photos when `refresh=True` or when the local DB is empty (unless `offline=True`).
    - Accepts an optional `client_factory` for dependency inversion and offline testing.
    """
    paths = get_workspace_paths(data_dir)
    core_db = CoreStore(paths["db"])

    migrated = core_db.migrate_legacy_parquet(paths["parquet"], thumb_dir=paths["thumbs"])
    if migrated > 0:
        log(f"[MIGRATION] Imported {migrated} items from existing catalog.parquet into state.db.")

    ap: MediaClient | None = None
    need_remote = refresh or core_db.count_media(include_trashed=True) == 0

    if need_remote and not offline:
        if client_factory is not None:
            ap = client_factory()
        else:
            cookies = load_cookies(paths["env"])
            log("[INFO] Authenticating with Amazon Photos...")
            ap = SafeAmazonPhotos(cookies=cookies, db_path=paths["parquet"])
        log("[INFO] Fetching library catalog from Amazon Photos...")
        df = ap.fetch_catalog(include_videos=include_videos)
        if not df.empty:
            df.to_parquet(paths["parquet"], index=False)
            upserted = core_db.upsert_catalog_df(df, thumb_dir=paths["thumbs"])
            core_db.set_meta("last_sync_at", utc_now_iso())
            log(f"[OK] Catalog updated in state.db ({upserted} items).")
        else:
            logger.warning("Amazon Photos API returned an empty catalog.")
            log("[WARN] No media returned by Amazon Photos API.")

    return core_db, ap
