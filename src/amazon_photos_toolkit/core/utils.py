"""Pure formatting, coercion, and deterministic key helpers shared across modules."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_pair_key(node_ids: list[str]) -> str:
    """Deterministic key for a pair/group of node IDs."""
    return "|".join(sorted(str(x).strip() for x in node_ids if str(x).strip()))


def dedup_node_ids(node_ids: list[str]) -> list[str]:
    """Strip, filter empty values, and deduplicate node IDs preserving order."""
    return list(dict.fromkeys(str(x).strip() for x in node_ids if str(x).strip()))


def safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or pd.isna(val):
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def safe_float(val: Any, default: float | None = None) -> float | None:
    try:
        if val is None or pd.isna(val):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def safe_str(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val)


def format_size(num_bytes: Any) -> str:
    try:
        b = float(num_bytes)
    except (TypeError, ValueError):
        return "—"
    if pd.isna(b) or b <= 0:
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {unit}" if unit != "B" else f"{int(b)} B"
        b /= 1024
    return f"{b:.2f} TB"
