"""Shared clustering and MD5 bucketing helpers for duplicate detectors."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from amazon_photos_toolkit.core.utils import safe_int, safe_str


class DisjointSet:
    """Path-compressed Union-Find structure for grouping similar media items."""

    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra

    def clusters(self, min_size: int = 2) -> list[list[int]]:
        buckets: dict[int, list[int]] = defaultdict(list)
        for idx in range(len(self.parent)):
            buckets[self.find(idx)].append(idx)
        return [idxs for idxs in buckets.values() if len(idxs) >= min_size]


def group_nodes_by_md5(
    nodes: list[dict[str, Any]],
    media_type: str,
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Return deterministically sorted `(md5_hash, nodes)` pairs grouped by `(md5, size)`."""
    by_key: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        if node.get("media_type", "photo") != media_type:
            continue
        md5 = safe_str(node.get("md5")).strip()
        if md5:
            by_key[(md5, safe_int(node.get("size")))].append(node)

    duplicates: list[tuple[str, list[dict[str, Any]]]] = []
    for (md5_hash, _size), grp in by_key.items():
        if len(grp) < 2:
            continue
        grp_sorted = sorted(
            grp,
            key=lambda n: (
                safe_str(n.get("created_date")) or "9999",
                len(safe_str(n.get("name"))),
                safe_str(n.get("name")),
            ),
        )
        duplicates.append((md5_hash, grp_sorted))
    return duplicates
