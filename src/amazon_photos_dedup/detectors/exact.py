"""Exact duplicate photo detection by MD5 hash."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from amazon_photos_dedup.detectors import node_to_item
from amazon_photos_dedup.store import safe_str


def find_exact_duplicates(nodes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], set[str]]:
    """
    Group exact duplicate photos by identical MD5 hash.

    Returns `(groups, exact_node_ids)`.
    """
    by_md5: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        if node.get("media_type", "photo") != "photo":
            continue
        md5 = safe_str(node.get("md5")).strip()
        if md5:
            by_md5[md5].append(node)

    groups: list[dict[str, Any]] = []
    exact_node_ids: set[str] = set()

    for md5_hash, grp in by_md5.items():
        if len(grp) < 2:
            continue
        # Keep oldest / shortest filename first
        grp_sorted = sorted(
            grp,
            key=lambda n: (
                safe_str(n.get("created_date")) or "9999",
                len(safe_str(n.get("name"))),
                safe_str(n.get("name")),
            ),
        )
        items = []
        for idx, node in enumerate(grp_sorted):
            nid = safe_str(node["node_id"])
            exact_node_ids.add(nid)
            items.append(node_to_item(node, suggested_remove=(idx > 0)))

        groups.append(
            {
                "group_id": f"md5-{md5_hash[:10]}",
                "type": "exact",
                "reason": f"MD5 idêntico ({md5_hash[:12]}…)",
                "day": items[0]["day"],
                "items": items,
            }
        )

    groups.sort(
        key=lambda g: g["items"][0]["size"] * max(1, len(g["items"]) - 1),
        reverse=True,
    )
    return groups, exact_node_ids
