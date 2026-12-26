"""Safe Amazon Photos facade (composition over inheritance) + MediaClient Protocol.

SAFETY GUARANTEE:
`SafeAmazonPhotos` does NOT inherit from `AmazonPhotos`. It wraps a private
`_PatchedAmazonPhotos` instance and exposes ONLY read, thumbnail, `move_to_trash`
(Recycle Bin), and `restore_from_trash` operations. Permanent removal is structurally
impossible through this facade.
"""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
import pandas as pd
from amazon_photos import AmazonPhotos
from tqdm.asyncio import tqdm_asyncio

from amazon_photos_toolkit.core.config import Settings
from amazon_photos_toolkit.core.utils import dedup_node_ids

logger = logging.getLogger(__name__)

NODE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
MAX_THUMB_BYTES = 10 * 1024 * 1024  # 10 MB cap for thumbnail downloads
_ALLOWED_REDIRECT_SUFFIXES = (
    ".amazon.com",
    ".amazon.es",
    ".amazon.co.uk",
    ".amazon.de",
    ".amazon.fr",
    ".amazon.it",
    ".amazon.ca",
    ".amazon.co.jp",
    ".amazon.com.au",
    ".amazon.com.br",
    ".amazonaws.com",
    ".cloudfront.net",
)


def validate_node_id(node_id: str) -> str:
    """Ensure node_id strictly matches Amazon Photos safe identifier syntax."""
    if not NODE_ID_RE.fullmatch(node_id):
        raise ValueError("Invalid node_id format.")
    return node_id


async def _check_redirect_host(response: httpx.Response) -> None:
    """Block HTTP redirects to untrusted external hosts so cookies can never leak."""
    if response.is_redirect:
        location = response.headers.get("location", "")
        host = (urlparse(location).hostname or "").lower()
        if host and not host.endswith(_ALLOWED_REDIRECT_SUFFIXES):
            raise httpx.HTTPError(f"Blocked redirect to untrusted host: {host}")


def _extract_cookie_domain(url: str) -> str:
    host = (urlparse(url).hostname or "www.amazon.com").lower()
    parts = host.split(".")
    # Handle 3-label country domains like amazon.co.uk / amazon.co.jp / amazon.com.br
    if len(parts) >= 3 and parts[-2] in {"co", "com"}:
        return "." + ".".join(parts[-3:])
    if len(parts) >= 2:
        return "." + ".".join(parts[-2:])
    return host


def _is_valid_image_response(response: httpx.Response) -> bool:
    content_type = response.headers.get("content-type", "").lower()
    if content_type and not content_type.startswith("image/"):
        return False
    return 0 < len(response.content) <= MAX_THUMB_BYTES


class MediaClient(Protocol):
    """Typed client abstraction used across core services, scanners, and modules."""

    def fetch_catalog(self, include_videos: bool = False) -> pd.DataFrame: ...

    async def download_thumbnails(
        self,
        node_ids: list[str],
        thumb_dir: Path,
        thumb_width: int = 384,
        max_connections: int | None = None,
        show_progress: bool = True,
    ) -> dict[str, Path]: ...

    async def download_single_thumbnail(
        self,
        node_id: str,
        out_path: Path,
        width: int = 1200,
    ) -> Path | None: ...

    def move_to_trash(self, node_ids: list[str]) -> list[Any]: ...

    def restore_from_trash(self, node_ids: list[str]) -> Any: ...


class _PatchedAmazonPhotos(AmazonPhotos):
    """
    Internal subclass isolating amazon_photos==0.0.97 runtime workarounds:
    1. Overrides `get_folders()` to avoid Python 3.13 `TypeError: 'CancelledError' object is not iterable`.
    2. Overrides `process()` with `http2=False`, original cookies, and bounded concurrency.
    3. Preserves original cookies including hyphenated keys (`ubid-main` / `at-main`).
    """

    def __init__(
        self,
        cookies: dict[str, str],
        db_path: str | Path = "ap.parquet",
        max_connections: int = 8,
        **kwargs: Any,
    ) -> None:
        self._raw_cookies = dict(cookies)
        self._default_max_connections = max_connections
        super().__init__(cookies=cookies, db_path=db_path, tmp="", **kwargs)

    def get_folders(self) -> list[dict[str, Any]]:
        """Workaround for Python 3.13 CancelledError iteration bug in amazon-photos==0.0.97."""
        return []

    async def process(self, fns: Any, max_connections: int | None = None, **kwargs: Any) -> Any:
        """Force HTTP/1.1, original cookies, and bounded concurrency."""
        kwargs.setdefault("http2", False)
        kwargs.setdefault("cookies", self._raw_cookies)
        return await super().process(
            fns,
            max_connections=max_connections or self._default_max_connections,
            **kwargs,
        )


class SafeAmazonPhotos:
    """
    Composition-based facade around `_PatchedAmazonPhotos`.

    Exposes strictly read, thumbnail, Recycle Bin (`move_to_trash`), and `restore_from_trash`
    operations — permanent deletion methods do not exist on this class.
    """

    def __init__(
        self,
        cookies: dict[str, str],
        db_path: str | Path = "ap.parquet",
        settings: Settings | None = None,
        **kwargs: Any,
    ) -> None:
        self._raw_cookies = dict(cookies)
        self._settings = settings or Settings.from_env()
        self._ap = _PatchedAmazonPhotos(
            cookies=cookies,
            db_path=db_path,
            max_connections=self._settings.max_connections,
            **kwargs,
        )

    def _build_async_client(self) -> httpx.AsyncClient:
        jar = httpx.Cookies()
        cookie_domain = _extract_cookie_domain(self._ap.thumb_url)
        for k, v in self._raw_cookies.items():
            jar.set(k, v, domain=cookie_domain)
        return httpx.AsyncClient(
            http2=False,
            headers=dict(self._ap.client.headers),
            cookies=jar,
            follow_redirects=True,
            event_hooks={"response": [_check_redirect_host]},
            timeout=self._settings.http_timeout,
        )

    def fetch_catalog(self, include_videos: bool = False) -> pd.DataFrame:
        """Fetch photos (and optionally videos) from the Amazon Photos library."""
        if include_videos:
            df = self._ap.query("type:(PHOTOS OR VIDEOS)")
        else:
            df = self._ap.photos()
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
        max_connections: int | None = None,
        show_progress: bool = True,
    ) -> dict[str, Path]:
        """Download missing thumbnails into `thumb_dir` using HTTP/1.1."""
        thumb_dir.mkdir(parents=True, exist_ok=True)
        owner_id = self._ap.root["ownerId"]
        result: dict[str, Path] = {}
        to_download: list[str] = []

        for nid in dedup_node_ids(node_ids):
            if not NODE_ID_RE.fullmatch(nid):
                logger.warning("Skipping invalid node_id during thumbnail download.")
                continue
            p = thumb_dir / f"{nid}.jpg"
            if p.exists() and p.stat().st_size > 0:
                result[nid] = p
            else:
                to_download.append(nid)

        if not to_download:
            return result

        concurrency = max_connections or self._settings.thumb_max_connections
        sem = asyncio.Semaphore(concurrency)

        async def fetch_one(client: httpx.AsyncClient, nid: str) -> tuple[str, Path | None]:
            url = f"{self._ap.thumb_url}/{nid}"
            params = {"ownerId": owner_id, "viewBox": str(thumb_width)}
            out_path = thumb_dir / f"{nid}.jpg"
            for attempt in range(self._settings.max_retries):
                try:
                    async with sem:
                        r = await client.get(url, params=params)
                    if r.status_code == 200 and _is_valid_image_response(r):
                        out_path.write_bytes(r.content)
                        return nid, out_path
                    if r.status_code in (429, 500, 502, 503, 504):
                        await asyncio.sleep(1.5 * (attempt + 1))
                        continue
                    logger.warning("Thumbnail %s returned HTTP %s", nid, r.status_code)
                    return nid, None
                except Exception as exc:
                    logger.warning("Thumbnail %s attempt %d failed: %s", nid, attempt + 1, exc)
                    await asyncio.sleep(1.0 * (attempt + 1))
            return nid, None

        async with self._build_async_client() as client:
            tasks = [fetch_one(client, nid) for nid in to_download]
            if show_progress:
                downloaded = await tqdm_asyncio.gather(*tasks, desc="Thumbnails")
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
        validate_node_id(node_id)
        if out_path.exists() and out_path.stat().st_size > 0:
            return out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        owner_id = self._ap.root["ownerId"]
        url = f"{self._ap.thumb_url}/{node_id}"
        params = {"ownerId": owner_id, "viewBox": str(width)}
        try:
            async with self._build_async_client() as client:
                r = await client.get(url, params=params)
                if r.status_code == 200 and _is_valid_image_response(r):
                    out_path.write_bytes(r.content)
                    return out_path
                logger.warning("On-demand thumbnail %s (%dpx) rejected (HTTP %s)", node_id, width, r.status_code)
        except Exception as exc:
            logger.warning("On-demand thumbnail %s (%dpx) failed: %s", node_id, width, exc)
            return None
        return None

    def move_to_trash(self, node_ids: list[str]) -> list[Any]:
        """Safely move nodes to Amazon Photos Recycle Bin via `self._ap.trash()`."""
        clean_ids = [validate_node_id(nid) for nid in dedup_node_ids(node_ids)]
        if not clean_ids:
            return []
        return self._ap.trash(clean_ids)

    def restore_from_trash(self, node_ids: list[str]) -> Any:
        """Restore previously trashed nodes from Recycle Bin via `self._ap.restore()`."""
        clean_ids = [validate_node_id(nid) for nid in dedup_node_ids(node_ids)]
        if not clean_ids:
            return None
        return self._ap.restore(clean_ids)
