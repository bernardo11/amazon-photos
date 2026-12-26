"""Runtime configuration loaded from environment variables (12-Factor Factor III)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Operational tunables for Amazon Photos HTTP transport and thumbnail downloads."""

    http_timeout: float = 30.0
    max_connections: int = 8
    thumb_max_connections: int = 16
    max_retries: int = 4

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            http_timeout=_env_float("AMAZON_PHOTOS_HTTP_TIMEOUT", 30.0),
            max_connections=_env_int("AMAZON_PHOTOS_MAX_CONNECTIONS", 8),
            thumb_max_connections=_env_int("AMAZON_PHOTOS_THUMB_MAX_CONNECTIONS", 16),
            max_retries=_env_int("AMAZON_PHOTOS_MAX_RETRIES", 4),
        )
