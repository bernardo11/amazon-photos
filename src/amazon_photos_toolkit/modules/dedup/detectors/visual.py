"""Visual duplicate detection via perceptual hash (pHash) + Laplacian sharpness scoring."""

from __future__ import annotations

import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

import imagehash
import numpy as np
from PIL import Image

from amazon_photos_toolkit.core.utils import safe_int, safe_str
from amazon_photos_toolkit.modules.dedup.detectors import DetectionResult, node_to_item
from amazon_photos_toolkit.modules.dedup.detectors._clustering import DisjointSet

logger = logging.getLogger(__name__)
Image.MAX_IMAGE_PIXELS = 25_000_000


def compute_sharpness(img: Image.Image) -> float:
    """Compute image sharpness via variance of the discrete 2D Laplacian using Pillow + NumPy."""
    gray = img.convert("L")
    max_side = 384
    if max(gray.size) > max_side:
        gray = gray.copy()
        gray.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
    arr = np.asarray(gray, dtype=np.float32)
    if arr.shape[0] < 3 or arr.shape[1] < 3:
        return 0.0
    laplacian = (
        arr[:-2, 1:-1]
        + arr[2:, 1:-1]
        + arr[1:-1, :-2]
        + arr[1:-1, 2:]
        - 4.0 * arr[1:-1, 1:-1]
    )
    return float(np.var(laplacian))


def compute_image_features(image_path: Path) -> tuple[str | None, float | None]:
    """Compute `(phash_hex, sharpness_score)` for a single image file."""
    try:
        with Image.open(image_path) as img:
            ph = str(imagehash.phash(img))
            sharp = compute_sharpness(img)
            return ph, sharp
    except Exception as exc:
        logger.warning("Failed to compute image features for %s: %s", image_path, exc)
        return None, None


def get_visual_candidate_ids(
    nodes: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Select photos taken on the same day with different filenames (one representative per MD5)."""
    seen_md5: set[str] = set()
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for node in nodes:
        if node.get("media_type", "photo") != "photo":
            continue
        day = safe_str(node.get("capture_day"))
        if not day:
            continue
        md5 = safe_str(node.get("md5")).strip()
        if md5:
            if md5 in seen_md5:
                continue
            seen_md5.add(md5)
        by_day[day].append(node)

    candidate_days: dict[str, list[dict[str, Any]]] = {}
    candidate_ids: list[str] = []
    for day, grp in by_day.items():
        unique_names = {safe_str(n.get("name")).lower() for n in grp}
        if len(grp) >= 2 and len(unique_names) >= 2:
            candidate_days[day] = grp
            candidate_ids.extend(safe_str(n["node_id"]) for n in grp)

    return candidate_days, candidate_ids


def detect_visual_duplicates(
    nodes: list[dict[str, Any]],
    thumb_dir: Path,
    phash_threshold: int = 6,
) -> DetectionResult:
    """Cluster visually similar photos captured on the same day using cached or newly computed pHash."""
    candidate_days, _ = get_visual_candidate_ids(nodes)
    if not candidate_days:
        return DetectionResult()

    hashes: dict[str, imagehash.ImageHash] = {}
    sharpness_map: dict[str, float] = {}
    feature_updates: list[tuple[str, str | None, float | None, str | None]] = []

    for grp in candidate_days.values():
        for node in grp:
            nid = safe_str(node["node_id"])
            cached_ph = safe_str(node.get("phash"))
            cached_sharp = node.get("sharpness_score")
            thumb_path = thumb_dir / f"{nid}.jpg"

            if cached_ph and cached_sharp is not None:
                try:
                    hashes[nid] = imagehash.hex_to_hash(cached_ph)
                    sharpness_map[nid] = float(cached_sharp)
                    continue
                except Exception as exc:
                    logger.warning("Invalid cached pHash for %s; recomputing: %s", nid, exc)

            if thumb_path.exists() and thumb_path.stat().st_size > 0:
                ph_hex, sharp = compute_image_features(thumb_path)
                if ph_hex is not None:
                    hashes[nid] = imagehash.hex_to_hash(ph_hex)
                    if sharp is not None:
                        sharpness_map[nid] = sharp
                    feature_updates.append((nid, ph_hex, sharp, str(thumb_path)))

    visual_groups: list[dict[str, Any]] = []
    matched_ids: set[str] = set()
    group_counter = 1

    for day, grp in sorted(candidate_days.items(), reverse=True):
        rows = [n for n in grp if safe_str(n["node_id"]) in hashes]
        if len(rows) < 2:
            continue

        dsu = DisjointSet(len(rows))
        min_dist_for_idx: dict[int, int] = {}
        n_rows = len(rows)
        for i in range(n_rows):
            nid_i = safe_str(rows[i]["node_id"])
            name_i = safe_str(rows[i].get("name")).lower()
            h_i = hashes[nid_i]
            for j in range(i + 1, n_rows):
                name_j = safe_str(rows[j].get("name")).lower()
                if name_i == name_j:
                    continue
                nid_j = safe_str(rows[j]["node_id"])
                dist = int(h_i - hashes[nid_j])
                if dist <= phash_threshold:
                    dsu.union(i, j)
                    min_dist_for_idx[i] = min(min_dist_for_idx.get(i, dist), dist)
                    min_dist_for_idx[j] = min(min_dist_for_idx.get(j, dist), dist)

        for indices in dsu.clusters(min_size=2):
            cluster_rows = []
            for i in indices:
                node_copy = dict(rows[i])
                nid = safe_str(node_copy["node_id"])
                matched_ids.add(nid)
                if nid in sharpness_map:
                    node_copy["sharpness_score"] = sharpness_map[nid]
                cluster_rows.append((node_copy, min_dist_for_idx.get(i, 0)))

            cluster_rows.sort(
                key=lambda pair: (
                    safe_int(pair[0].get("width")) * safe_int(pair[0].get("height")),
                    float(pair[0].get("sharpness_score") or 0.0),
                    safe_int(pair[0].get("size")),
                ),
                reverse=True,
            )

            items = [
                node_to_item(r, suggested_remove=(pos > 0), phash_dist=dist)
                for pos, (r, dist) in enumerate(cluster_rows)
            ]
            max_dist = max(d for _, d in cluster_rows)
            visual_groups.append(
                {
                    "group_id": f"visual-{group_counter:04d}",
                    "type": "visual",
                    "reason": f"Visual similarity same day (pHash ≤ {max_dist})",
                    "day": day,
                    "items": items,
                }
            )
            group_counter += 1

    return DetectionResult(
        groups=visual_groups,
        feature_updates=feature_updates,
        matched_node_ids=matched_ids,
    )


def find_visual_duplicates(
    nodes: list[dict[str, Any]],
    thumb_dir: Path,
    phash_threshold: int = 6,
) -> tuple[list[dict[str, Any]], list[tuple[str, str | None, float | None, str | None]]]:
    """Backwards-compatible tuple wrapper around `detect_visual_duplicates`."""
    res = detect_visual_duplicates(nodes, thumb_dir=thumb_dir, phash_threshold=phash_threshold)
    return res.groups, res.feature_updates
