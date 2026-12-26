"""Duplicate detection modules (exact MD5, visual pHash + sharpness, and videos)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from amazon_photos_toolkit.core.utils import format_size, safe_int, safe_str

TIER_ORDER: dict[str, int] = {
    "exact": 0,
    "identical": 1,
    "near": 2,
    "different": 3,
    "video": 4,
}


@dataclass
class DetectionResult:
    """Standardized return type for duplicate detection strategies."""

    groups: list[dict[str, Any]] = field(default_factory=list)
    feature_updates: list[tuple[str, str | None, float | None, str | None]] = field(default_factory=list)
    matched_node_ids: set[str] = field(default_factory=set)


def node_to_item(
    node: dict[str, Any],
    suggested_remove: bool = False,
    phash_dist: int | None = None,
) -> dict[str, Any]:
    nid = safe_str(node.get("node_id"))
    width = safe_int(node.get("width"))
    height = safe_int(node.get("height"))
    size = safe_int(node.get("size"))
    name = safe_str(node.get("name"))
    ext = safe_str(node.get("extension"))
    if not ext and "." in name:
        ext = Path(name).suffix.lower().lstrip(".").upper()
    sharpness = node.get("sharpness_score")
    duration = node.get("duration")

    return {
        "node_id": nid,
        "name": name,
        "media_type": safe_str(node.get("media_type")) or "photo",
        "ext": ext or ("VID" if node.get("media_type") == "video" else "IMG"),
        "size": size,
        "size_human": format_size(size),
        "width": width,
        "height": height,
        "pixels": width * height,
        "duration": round(float(duration), 2) if duration is not None else None,
        "md5": safe_str(node.get("md5")),
        "date": safe_str(node.get("capture_date")),
        "day": safe_str(node.get("capture_day")),
        "sharpness": round(float(sharpness), 1) if sharpness is not None else None,
        "thumb": f"/api/core/thumb/{nid}?width=384",
        "suggested_remove": suggested_remove,
        "phash_dist": phash_dist,
    }


def enrich_groups(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Enrich duplicate groups with tiers, savings, sharpness winner, and comparative deltas."""
    enriched: list[dict[str, Any]] = []

    for g in groups:
        g_copy = dict(g)
        items = [dict(it) for it in g.get("items", [])]
        g_type = g_copy.get("type", "visual")

        if g_type == "video":
            tier = "video"
            max_dist = 0
        elif g_type == "exact":
            tier = "exact"
            max_dist = 0
        else:
            dists = [int(it["phash_dist"]) for it in items if it.get("phash_dist") is not None]
            max_dist = max(dists) if dists else 0
            if max_dist == 0:
                tier = "identical"
            elif max_dist <= 4:
                tier = "near"
            else:
                tier = "different"

        g_copy["tier"] = tier
        g_copy["max_dist"] = max_dist

        parsed_times = [pd.to_datetime(it.get("date"), errors="coerce") for it in items]
        valid_times = [t for t in parsed_times if pd.notna(t)]
        base_time = min(valid_times) if valid_times else None
        max_size = max((int(it.get("size") or 0) for it in items), default=0)
        max_pixels = max((int(it.get("pixels") or 0) for it in items), default=0)

        sharp_vals = [
            float(it["sharpness"])
            for it in items
            if it.get("sharpness") is not None and float(it["sharpness"]) > 0
        ]
        max_sharp = max(sharp_vals) if len(sharp_vals) >= 2 else None
        min_sharp = min(sharp_vals) if len(sharp_vals) >= 2 else None
        has_sharp_winner = (
            max_sharp is not None
            and min_sharp is not None
            and max_sharp > 0
            and ((max_sharp - min_sharp) / max_sharp) >= 0.08
        )

        savings_bytes = sum(int(it.get("size") or 0) for it in items if it.get("suggested_remove"))
        if savings_bytes == 0 and len(items) > 1:
            sizes_sorted = sorted((int(it.get("size") or 0) for it in items), reverse=True)
            savings_bytes = sum(sizes_sorted[1:])

        for it, dt in zip(items, parsed_times):
            if base_time is not None and pd.notna(dt):
                it["delta_seconds"] = int(round((dt - base_time).total_seconds()))
            else:
                it["delta_seconds"] = None
            sz = int(it.get("size") or 0)
            it["size_pct_diff"] = int(round(((sz - max_size) / max_size) * 100)) if max_size > 0 else 0
            it["is_lower_res"] = max_pixels > 0 and int(it.get("pixels") or 0) < max_pixels
            it["is_sharpest"] = (
                has_sharp_winner
                and it.get("sharpness") is not None
                and float(it["sharpness"]) == max_sharp
            )

        g_copy["savings_bytes"] = savings_bytes
        g_copy["savings_human"] = format_size(savings_bytes)
        g_copy["items"] = items
        enriched.append(g_copy)

    enriched.sort(
        key=lambda g: (TIER_ORDER.get(g["tier"], 9), -int(g["savings_bytes"]), g.get("day", "")),
    )
    return enriched
