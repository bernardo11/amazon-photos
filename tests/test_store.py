"""Unit tests for SQLite DedupStore persistence and legacy parquet migration."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from amazon_photos_dedup.detectors import enrich_groups
from amazon_photos_dedup.detectors.exact import find_exact_duplicates
from amazon_photos_dedup.store import DedupStore


def test_store_lifecycle_and_migration(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    parquet_path = tmp_path / "catalog.parquet"

    df = pd.DataFrame(
        [
            {"id": "p1", "name": "a.jpg", "contentType": "image/jpeg", "size": 2000, "md5": "same", "image.width": 800, "image.height": 600, "createdDate": "2026-01-01T10:00:00Z"},
            {"id": "p2", "name": "a_copy.jpg", "contentType": "image/jpeg", "size": 2000, "md5": "same", "image.width": 800, "image.height": 600, "createdDate": "2026-01-02T10:00:00Z"},
        ]
    )
    df.to_parquet(parquet_path, index=False)

    store = DedupStore(db_path)
    migrated = store.migrate_legacy_parquet(parquet_path)
    assert migrated == 2
    assert store.count_media() == 2

    # Caching phash & sharpness survives subsequent upsert
    store.update_visual_features([("p1", "ff00ff00ff00ff00", 123.4, "")])
    store.upsert_catalog_df(df)
    p1 = store.get_media_node("p1")
    assert p1 is not None
    assert p1["phash"] == "ff00ff00ff00ff00"
    assert abs(p1["sharpness_score"] - 123.4) < 0.01

    # Groups + selections + ignored_pairs
    nodes = store.get_media_nodes()
    exact_groups, _ = find_exact_duplicates(nodes)
    store.replace_groups(enrich_groups(exact_groups))

    store.set_selection("p2", True, exact_groups[0]["group_id"])
    assert store.get_selected_trash_ids() == ["p2"]

    pair_key = store.ignore_group(exact_groups[0]["group_id"], ["p1", "p2"])
    assert store.get_selected_trash_ids() == []
    assert len(store.get_groups(include_ignored=False)) == 0
    assert len(store.get_groups(include_ignored=True)) == 1

    store.unignore_group(pair_key)
    assert len(store.get_groups(include_ignored=False)) == 1

    # Audit log
    run_id = store.record_audit_run("trash", ["p2"], total_bytes=2000)
    run = store.get_audit_run(run_id)
    assert run is not None
    assert run["node_ids"] == ["p2"]
    assert run["status"] == "completed"

    store.mark_audit_restored(run_id)
    run_after = store.get_audit_run(run_id)
    assert run_after is not None
    assert run_after["status"] == "restored"
