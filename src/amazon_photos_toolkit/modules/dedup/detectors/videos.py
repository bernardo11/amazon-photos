"""Duplicate video detection by exact MD5 and heuristic (duration + size + capture day)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from amazon_photos_toolkit.core.utils import safe_int, safe_str
from amazon_photos_toolkit.modules.dedup.detectors import DetectionResult, node_to_item
from amazon_photos_toolkit.modules.dedup.detectors._clustering import DisjointSet, group_nodes_by_md5


def detect_video_duplicates(
    nodes: list[dict[str, Any]],
    duration_tolerance_sec: float = 1.5,
    size_tolerance_ratio: float = 0.05,
) -> DetectionResult:
    """Detect duplicate videos via exact MD5 and same-day duration+size heuristic."""
    videos = [n for n in nodes if n.get("media_type") == "video"]
    if len(videos) < 2:
        return DetectionResult()

    groups: list[dict[str, Any]] = []
    grouped_ids: set[str] = set()

    for md5_hash, grp_sorted in group_nodes_by_md5(videos, media_type="video"):
        items = []
        for idx, node in enumerate(grp_sorted):
            grouped_ids.add(safe_str(node["node_id"]))
            items.append(node_to_item(node, suggested_remove=(idx > 0)))
        groups.append(
            {
                "group_id": f"vid-md5-{md5_hash[:10]}",
                "type": "video",
                "reason": f"Exact Video MD5 ({md5_hash[:12]}…)",
                "day": items[0]["day"],
                "items": items,
            }
        )

    remaining = [v for v in videos if safe_str(v["node_id"]) not in grouped_ids]
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in remaining:
        day = safe_str(v.get("capture_day"))
        dur = v.get("duration")
        size = safe_int(v.get("size"))
        if day and dur is not None and float(dur) > 0 and size > 0:
            by_day[day].append(v)

    heuristic_counter = 1
    for day, day_vids in sorted(by_day.items(), reverse=True):
        if len(day_vids) < 2:
            continue
        dsu = DisjointSet(len(day_vids))
        n_vids = len(day_vids)
        for i in range(n_vids):
            dur_i = float(day_vids[i]["duration"])
            size_i = safe_int(day_vids[i]["size"])
            for j in range(i + 1, n_vids):
                dur_j = float(day_vids[j]["duration"])
                size_j = safe_int(day_vids[j]["size"])
                if abs(dur_i - dur_j) <= duration_tolerance_sec:
                    max_s = max(size_i, size_j)
                    if max_s > 0 and abs(size_i - size_j) / max_s <= size_tolerance_ratio:
                        dsu.union(i, j)

        for indices in dsu.clusters(min_size=2):
            cluster_vids = [day_vids[i] for i in indices]
            cluster_vids.sort(
                key=lambda n: (
                    safe_int(n.get("width")) * safe_int(n.get("height")),
                    safe_int(n.get("size")),
                ),
                reverse=True,
            )
            items = []
            for pos, n in enumerate(cluster_vids):
                grouped_ids.add(safe_str(n["node_id"]))
                items.append(node_to_item(n, suggested_remove=(pos > 0)))
            dur_label = f"{items[0]['duration']}s" if items[0].get("duration") is not None else "—"
            groups.append(
                {
                    "group_id": f"vid-sim-{heuristic_counter:04d}",
                    "type": "video",
                    "reason": f"Similar video same day (~{dur_label}, size ±{int(size_tolerance_ratio * 100)}%)",
                    "day": day,
                    "items": items,
                }
            )
            heuristic_counter += 1

    return DetectionResult(groups=groups, matched_node_ids=grouped_ids)


def find_video_duplicates(
    nodes: list[dict[str, Any]],
    duration_tolerance_sec: float = 1.5,
    size_tolerance_ratio: float = 0.05,
) -> list[dict[str, Any]]:
    """Backwards-compatible list wrapper around `detect_video_duplicates`."""
    return detect_video_duplicates(
        nodes,
        duration_tolerance_sec=duration_tolerance_sec,
        size_tolerance_ratio=size_tolerance_ratio,
    ).groups
