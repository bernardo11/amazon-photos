"""Duplicate video detection by exact MD5 and heuristic (duration + size + capture day)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from amazon_photos_dedup.detectors import node_to_item
from amazon_photos_dedup.store import safe_int, safe_str


def find_video_duplicates(
    nodes: list[dict[str, Any]],
    duration_tolerance_sec: float = 1.5,
    size_tolerance_ratio: float = 0.05,
) -> list[dict[str, Any]]:
    """
    Detect duplicate videos via:
    1. Exact MD5 match.
    2. Heuristic match: same capture day, similar duration (within `duration_tolerance_sec`)
       and similar file size (within `size_tolerance_ratio`).
    """
    videos = [n for n in nodes if n.get("media_type") == "video"]
    if len(videos) < 2:
        return []

    groups: list[dict[str, Any]] = []
    grouped_ids: set[str] = set()

    # 1. Exact MD5 match for videos
    by_md5: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in videos:
        md5 = safe_str(v.get("md5")).strip()
        if md5:
            by_md5[md5].append(v)

    for md5_hash, grp in by_md5.items():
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
        items = []
        for idx, node in enumerate(grp_sorted):
            grouped_ids.add(safe_str(node["node_id"]))
            items.append(node_to_item(node, suggested_remove=(idx > 0)))
        groups.append(
            {
                "group_id": f"vid-md5-{md5_hash[:10]}",
                "type": "video",
                "reason": f"Vídeo MD5 idêntico ({md5_hash[:12]}…)",
                "day": items[0]["day"],
                "items": items,
            }
        )

    # 2. Heuristic match: same day + similar duration + similar size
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
        parent = list(range(len(day_vids)))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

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
                        union(i, j)

        clusters: dict[int, list[int]] = defaultdict(list)
        for idx in range(n_vids):
            clusters[find(idx)].append(idx)

        for indices in clusters.values():
            if len(indices) < 2:
                continue
            cluster_vids = [day_vids[i] for i in indices]
            cluster_vids.sort(
                key=lambda n: (
                    safe_int(n.get("width")) * safe_int(n.get("height")),
                    safe_int(n.get("size")),
                ),
                reverse=True,
            )
            items = [
                node_to_item(n, suggested_remove=(pos > 0))
                for pos, n in enumerate(cluster_vids)
            ]
            dur_label = f"{items[0]['duration']}s" if items[0].get("duration") is not None else "—"
            groups.append(
                {
                    "group_id": f"vid-sim-{heuristic_counter:04d}",
                    "type": "video",
                    "reason": f"Vídeo semelhante no mesmo dia (duração ~{dur_label}, tamanho ±{int(size_tolerance_ratio * 100)}%)",
                    "day": day,
                    "items": items,
                }
            )
            heuristic_counter += 1

    return groups
