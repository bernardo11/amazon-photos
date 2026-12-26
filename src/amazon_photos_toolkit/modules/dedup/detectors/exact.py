"""Exact duplicate photo detection by MD5 hash."""

from __future__ import annotations

from typing import Any

from amazon_photos_toolkit.core.utils import safe_str
from amazon_photos_toolkit.modules.dedup.detectors import DetectionResult, node_to_item
from amazon_photos_toolkit.modules.dedup.detectors._clustering import group_nodes_by_md5


def detect_exact_duplicates(nodes: list[dict[str, Any]]) -> DetectionResult:
    """Group exact duplicate photos by identical MD5 hash."""
    groups: list[dict[str, Any]] = []
    exact_node_ids: set[str] = set()

    for md5_hash, grp_sorted in group_nodes_by_md5(nodes, media_type="photo"):
        items = []
        for idx, node in enumerate(grp_sorted):
            nid = safe_str(node["node_id"])
            exact_node_ids.add(nid)
            items.append(node_to_item(node, suggested_remove=(idx > 0)))

        groups.append(
            {
                "group_id": f"md5-{md5_hash[:10]}",
                "type": "exact",
                "reason": f"Exact MD5 ({md5_hash[:12]}…)",
                "day": items[0]["day"],
                "items": items,
            }
        )

    groups.sort(
        key=lambda g: g["items"][0]["size"] * max(1, len(g["items"]) - 1),
        reverse=True,
    )
    return DetectionResult(groups=groups, matched_node_ids=exact_node_ids)


def find_exact_duplicates(nodes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], set[str]]:
    """Backwards-compatible tuple wrapper around `detect_exact_duplicates`."""
    res = detect_exact_duplicates(nodes)
    return res.groups, res.matched_node_ids
