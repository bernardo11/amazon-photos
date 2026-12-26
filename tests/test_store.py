"""Unit tests for CoreStore + DedupStore SQLite persistence and legacy parquet migration."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.modules.dedup.detectors import enrich_groups
from amazon_photos_toolkit.modules.dedup.detectors.exact import find_exact_duplicates
from amazon_photos_toolkit.modules.dedup.store import DedupStore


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

    core_db = CoreStore(db_path)
    dedup_store = DedupStore(core_db)

    migrated = core_db.migrate_legacy_parquet(parquet_path)
    assert migrated == 2
    assert core_db.count_media() == 2

    # Caching phash & sharpness survives subsequent upsert
    core_db.update_visual_features([("p1", "ff00ff00ff00ff00", 123.4, "")])
    core_db.upsert_catalog_df(df)
    p1 = core_db.get_media_node("p1")
    assert p1 is not None
    assert p1["phash"] == "ff00ff00ff00ff00"
    assert abs(p1["sharpness_score"] - 123.4) < 0.01

    # Groups + O(1) get_group + bulk sum_media_bytes + selections + ignored_pairs
    assert core_db.sum_media_bytes(["p1", "p2"]) == 4000
    nodes = core_db.get_media_nodes()
    exact_groups, _ = find_exact_duplicates(nodes)
    dedup_store.replace_groups(enrich_groups(exact_groups))

    single = dedup_store.get_group(exact_groups[0]["group_id"])
    assert single is not None
    assert single["group_id"] == exact_groups[0]["group_id"]

    dedup_store.set_selection("p2", True, exact_groups[0]["group_id"])
    assert dedup_store.get_selected_trash_ids() == ["p2"]

    pair_key = dedup_store.ignore_group(exact_groups[0]["group_id"], ["p1", "p2"])
    assert dedup_store.get_selected_trash_ids() == []
    assert len(dedup_store.get_groups(include_ignored=False)) == 0
    assert len(dedup_store.get_groups(include_ignored=True)) == 1

    dedup_store.unignore_group(pair_key)
    assert len(dedup_store.get_groups(include_ignored=False)) == 1

    # Audit log with module_id
    run_id = core_db.record_audit_run("trash", ["p2"], total_bytes=2000, module_id="dedup")
    run = core_db.get_audit_run(run_id)
    assert run is not None
    assert run["node_ids"] == ["p2"]
    assert run["module_id"] == "dedup"
    assert run["status"] == "completed"

    core_db.mark_audit_restored(run_id)
    run_after = core_db.get_audit_run(run_id)
    assert run_after is not None
    assert run_after["status"] == "restored"
