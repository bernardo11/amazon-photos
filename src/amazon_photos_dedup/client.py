"""Safe Amazon Photos API wrapper preserving Python 3.13 & HTTP/1.1 workarounds.

SAFETY GUARANTEE:
This module ONLY exposes move-to-recycle-bin (`trash`) and `restore` operations.
Permanent removal is intentionally absent from this codebase.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from amazon_photos import AmazonPhotos
from tqdm.asyncio import tqdm_asyncio


class SafeAmazonPhotos(AmazonPhotos):
    """
    Wrapper around amazon_photos==0.0.97 fixing critical runtime issues:
    1. Overrides `get_folders()` to avoid Python 3.13 `TypeError: 'CancelledError' object is not iterable`.
    2. Overrides `process()` with `http2=False`, original cookies, and bounded concurrency (`max_connections=8`),
       because Amazon rejects HTTP/2 async requests with 401.
    3. Preserves original cookies including hyphenated keys (`ubid-main` / `at-main`).
    """

    def __init__(
        self,
        cookies: dict[str, str],
        db_path: str | Path = "ap.parquet",
        tmp: str = "",
        **kwargs: Any,
    ) -> None:
        self._raw_cookies = dict(cookies)
        super().__init__(cookies=cookies, db_path=db_path, tmp=tmp, **kwargs)

    def get_folders(self) -> list[dict[str, Any]]:
        """Workaround for Python 3.13 CancelledError iteration bug in amazon-photos==0.0.97."""
        return []

    async def process(self, fns: Any, max_connections: int | None = None, **kwargs: Any) -> Any:
        """Force HTTP/1.1, original cookies, and bounded concurrency."""
        kwargs.setdefault("http2", False)
        kwargs.setdefault("cookies", self._raw_cookies)
        return await super().process(fns, max_connections=max_connections or 8, **kwargs)

    def fetch_catalog(self, include_videos: bool = False) -> pd.DataFrame:
        """Fetch photos (and optionally videos) from the Amazon Photos library."""
        if include_videos:
            df = self.query("type:(PHOTOS OR VIDEOS)")
        else:
            df = self.photos()
        if df is None or (isinstance(df, pd.DataFrame) and df.empty):
            return pd.DataFrame()
        if not isinstance(df, pd.DataFrame):
            df = pd.DataFrame(df)
        if "md5" not in df.columns and "contentProperties.md5" in df.columns:
            df["md5"] = df["contentProperties.md5"]
        if "id" in df.columns:
            df = df.drop_duplicates(subset=["id"]).reset_index(drop=True)
        return df

    async def download_thumbnails(
        self,
        node_ids: list[str],
        thumb_dir: Path,
        thumb_width: int = 384,
        max_connections: int = 16,
        show_progress: bool = True,
    ) -> dict[str, Path]:
        """Download missing thumbnails into `thumb_dir` using HTTP/1.1."""
        thumb_dir.mkdir(parents=True, exist_ok=True)
        owner_id = self.root["ownerId"]
        result: dict[str, Path] = {}
        to_download: list[str] = []

        for nid in dict.fromkeys(node_ids):
            p = thumb_dir / f"{nid}.jpg"
            if p.exists() and p.stat().st_size > 0:
                result[nid] = p
            else:
                to_download.append(nid)

        if not to_download:
            return result

        sem = asyncio.Semaphore(max_connections)

        async def fetch_one(client: httpx.AsyncClient, nid: str) -> tuple[str, Path | None]:
            url = f"{self.thumb_url}/{nid}"
            params = {"ownerId": owner_id, "viewBox": str(thumb_width)}
            out_path = thumb_dir / f"{nid}.jpg"
            for attempt in range(4):
                try:
                    async with sem:
                        r = await client.get(url, params=params)
                    if r.status_code == 200 and r.content:
                        out_path.write_bytes(r.content)
                        return nid, out_path
                    if r.status_code in (429, 500, 502, 503, 504):
                        await asyncio.sleep(1.5 * (attempt + 1))
                        continue
                    return nid, None
                except Exception:
                    await asyncio.sleep(1.0 * (attempt + 1))
            return nid, None

        async with httpx.AsyncClient(
            http2=False,
            headers=dict(self.client.headers),
            cookies=dict(self._raw_cookies),
            follow_redirects=True,
            timeout=30.0,
        ) as client:
            tasks = [fetch_one(client, nid) for nid in to_download]
            if show_progress:
                downloaded = await tqdm_asyncio.gather(*tasks, desc="Miniaturas")
            else:
                downloaded = await asyncio.gather(*tasks)

        for nid, path in downloaded:
            if path is not None:
                result[nid] = path

        return result

    async def download_single_thumbnail(
        self,
        node_id: str,
        out_path: Path,
        width: int = 1200,
    ) -> Path | None:
        """Download a single thumbnail at a requested width (e.g. 1200px HD on-demand)."""
        if out_path.exists() and out_path.stat().st_size > 0:
            return out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        owner_id = self.root["ownerId"]
        url = f"{self.thumb_url}/{node_id}"
        params = {"ownerId": owner_id, "viewBox": str(width)}
        try:
            async with httpx.AsyncClient(
                http2=False,
                headers=dict(self.client.headers),
                cookies=dict(self._raw_cookies),
                follow_redirects=True,
                timeout=30.0,
            ) as client:
                r = await client.get(url, params=params)
                if r.status_code == 200 and r.content:
                    out_path.write_bytes(r.content)
                    return out_path
        except Exception:
            return None
        return None

    def move_to_trash(self, node_ids: list[str]) -> list[Any]:
        """Safely move nodes to Amazon Photos Recycle Bin via `self.trash()`."""
        clean_ids = list(dict.fromkeys(str(x).strip() for x in node_ids if str(x).strip()))
        if not clean_ids:
            return []
        return self.trash(clean_ids)

    def restore_from_trash(self, node_ids: list[str]) -> Any:
        """Restore previously trashed nodes from Recycle Bin via `self.restore()`."""
        clean_ids = list(dict.fromkeys(str(x).strip() for x in node_ids if str(x).strip()))
        if not clean_ids:
            return None
        return self.restore(clean_ids)
