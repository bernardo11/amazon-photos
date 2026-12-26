"""Typed dependency-injection context shared across core routes, services, and modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from amazon_photos_toolkit.core.auth import load_cookies
from amazon_photos_toolkit.core.client import MediaClient, SafeAmazonPhotos
from amazon_photos_toolkit.core.config import Settings
from amazon_photos_toolkit.core.db import CoreStore


@dataclass
class AppContext:
    """Shared runtime services injected into FastAPI routers, services, and modules."""

    paths: dict[str, Path]
    core_db: CoreStore
    client_factory: Callable[[], MediaClient] | None = None
    settings: Settings = field(default_factory=Settings.from_env)
    _cached_client: MediaClient | None = field(default=None, init=False, repr=False)

    def get_client(self) -> MediaClient:
        if self.client_factory is not None:
            return self.client_factory()
        if self._cached_client is None:
            cookies = load_cookies(self.paths["env"])
            self._cached_client = SafeAmazonPhotos(
                cookies=cookies,
                db_path=self.paths["parquet"],
                settings=self.settings,
            )
        return self._cached_client
