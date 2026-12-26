"""SQLite persistence for the Dedup module (duplicate_groups, ignored_pairs, selections)."""

from __future__ import annotations

import json
from typing import Any

from amazon_photos_toolkit.core.db import CoreStore
from amazon_photos_toolkit.core.utils import format_size, make_pair_key, utc_now_iso


class DedupStore:
    """Module-specific persistence operating on top of the shared CoreStore (`state.db`)."""

    def __init__(self, core_db: CoreStore) -> None:
        self.core_db = core_db
        self._init_schema()

    def _init_schema(self) -> None:
        with self.core_db.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS duplicate_groups (
                    group_id TEXT PRIMARY KEY,
                    group_type TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    day TEXT NOT NULL DEFAULT '',
                    max_dist INTEGER NOT NULL DEFAULT 0,
                    savings_bytes INTEGER NOT NULL DEFAULT 0,
                    items_json TEXT NOT NULL,
                    pair_key TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ignored_pairs (
                    pair_key TEXT PRIMARY KEY,
                    group_id TEXT NOT NULL DEFAULT '',
                    node_ids_json TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT 'user_marked',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS selections (
                    node_id TEXT PRIMARY KEY,
                    group_id TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL DEFAULT 'trash',
                    updated_at TEXT NOT NULL
                );
                """
            )

    def _hydrate_group_row(
        self,
        row: Any,
        ignored_keys: set[str],
        selections: dict[str, str],
        trashed_ids: set[str],
    ) -> dict[str, Any] | None:
        items = json.loads(row["items_json"])
        active_items = [it for it in items if it.get("node_id") not in trashed_ids]
        if len(active_items) < 2:
            return None

        pair_key = row["pair_key"] or make_pair_key([it["node_id"] for it in active_items])
        is_ignored = pair_key in ignored_keys

        selected_count = 0
        for it in active_items:
            nid = it["node_id"]
            is_sel = selections.get(nid) == "trash"
            it["selected"] = is_sel
            if is_sel:
                selected_count += 1

        status = "ignored" if is_ignored else ("selected" if selected_count > 0 else "pending")
        return {
            "group_id": row["group_id"],
            "type": row["group_type"],
            "tier": row["tier"],
            "reason": row["reason"],
            "day": row["day"],
            "max_dist": int(row["max_dist"]),
            "savings_bytes": int(row["savings_bytes"]),
            "savings_human": format_size(row["savings_bytes"]),
            "pair_key": pair_key,
            "ignored": is_ignored,
            "status": status,
            "selected_count": selected_count,
            "items": active_items,
        }

    # --- Duplicate Groups ---

    def replace_groups(self, groups: list[dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self.core_db.connect() as conn:
            conn.execute("DELETE FROM duplicate_groups")
            rows = []
            for g in groups:
                node_ids = [str(it["node_id"]) for it in g.get("items", [])]
                rows.append(
                    (
                        g["group_id"],
                        g.get("type", "visual"),
                        g.get("tier", "near"),
                        g.get("reason", ""),
                        g.get("day", ""),
                        int(g.get("max_dist", 0)),
                        int(g.get("savings_bytes", 0)),
                        json.dumps(g.get("items", []), ensure_ascii=False),
                        make_pair_key(node_ids),
                        now,
                    )
                )
            conn.executemany(
                """
                INSERT INTO duplicate_groups (
                    group_id, group_type, tier, reason, day, max_dist,
                    savings_bytes, items_json, pair_key, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def get_group(self, group_id: str) -> dict[str, Any] | None:
        """O(1) primary-key lookup for a single duplicate group."""
        with self.core_db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM duplicate_groups WHERE group_id=?",
                (group_id,),
            ).fetchone()
        if not row:
            return None
        return self._hydrate_group_row(
            row,
            ignored_keys=self.get_ignored_keys(),
            selections=self.get_selections_map(),
            trashed_ids=self.core_db.get_trashed_node_ids(),
        )

    def get_groups(self, include_ignored: bool = True) -> list[dict[str, Any]]:
        ignored_keys = self.get_ignored_keys()
        selections = self.get_selections_map()
        trashed_ids = self.core_db.get_trashed_node_ids()

        with self.core_db.connect() as conn:
            rows = conn.execute("SELECT * FROM duplicate_groups").fetchall()

        result: list[dict[str, Any]] = []
        for r in rows:
            hydrated = self._hydrate_group_row(r, ignored_keys, selections, trashed_ids)
            if hydrated is None:
                continue
            if not include_ignored and hydrated["ignored"]:
                continue
            result.append(hydrated)
        return result

    # --- Ignored Pairs ---

    def get_ignored_keys(self) -> set[str]:
        with self.core_db.connect() as conn:
            rows = conn.execute("SELECT pair_key FROM ignored_pairs").fetchall()
            return {str(r["pair_key"]) for r in rows}

    def ignore_group(self, group_id: str, node_ids: list[str], reason: str = "not_duplicate") -> str:
        pair_key = make_pair_key(node_ids)
        now = utc_now_iso()
        with self.core_db.connect() as conn:
            conn.execute(
                """
                INSERT INTO ignored_pairs (pair_key, group_id, node_ids_json, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(pair_key) DO UPDATE SET
                    group_id=excluded.group_id,
                    reason=excluded.reason,
                    created_at=excluded.created_at
                """,
                (pair_key, group_id, json.dumps(sorted(node_ids)), reason, now),
            )
            conn.executemany(
                "DELETE FROM selections WHERE node_id=?",
                [(nid,) for nid in node_ids],
            )
        return pair_key

    def unignore_group(self, pair_key: str) -> None:
        with self.core_db.connect() as conn:
            conn.execute("DELETE FROM ignored_pairs WHERE pair_key=?", (pair_key,))

    # --- Selections ---

    def get_selections_map(self) -> dict[str, str]:
        with self.core_db.connect() as conn:
            rows = conn.execute("SELECT node_id, action FROM selections").fetchall()
            return {str(r["node_id"]): str(r["action"]) for r in rows}

    def get_selected_trash_ids(self) -> list[str]:
        with self.core_db.connect() as conn:
            rows = conn.execute(
                """
                SELECT s.node_id
                FROM selections s
                LEFT JOIN media_nodes m ON m.node_id = s.node_id
                WHERE s.action = 'trash' AND COALESCE(m.trashed, 0) = 0
                ORDER BY s.updated_at ASC
                """
            ).fetchall()
            return [str(r["node_id"]) for r in rows]

    def set_selection(self, node_id: str, selected: bool, group_id: str = "") -> None:
        now = utc_now_iso()
        with self.core_db.connect() as conn:
            if selected:
                conn.execute(
                    """
                    INSERT INTO selections (node_id, group_id, action, updated_at)
                    VALUES (?, ?, 'trash', ?)
                    ON CONFLICT(node_id) DO UPDATE SET
                        group_id=excluded.group_id,
                        action='trash',
                        updated_at=excluded.updated_at
                    """,
                    (node_id, group_id, now),
                )
            else:
                conn.execute("DELETE FROM selections WHERE node_id=?", (node_id,))

    def set_selections_batch(self, items: list[tuple[str, bool, str]]) -> None:
        now = utc_now_iso()
        to_add = [(nid, gid, now) for nid, sel, gid in items if sel]
        to_remove = [(nid,) for nid, sel, _ in items if not sel]
        with self.core_db.connect() as conn:
            if to_add:
                conn.executemany(
                    """
                    INSERT INTO selections (node_id, group_id, action, updated_at)
                    VALUES (?, ?, 'trash', ?)
                    ON CONFLICT(node_id) DO UPDATE SET
                        group_id=excluded.group_id,
                        action='trash',
                        updated_at=excluded.updated_at
                    """,
                    to_add,
                )
            if to_remove:
                conn.executemany("DELETE FROM selections WHERE node_id=?", to_remove)

    def clear_selections(self) -> None:
        with self.core_db.connect() as conn:
            conn.execute("DELETE FROM selections")

    # --- Stats ---

    def compute_stats(self) -> dict[str, Any]:
        core_stats = self.core_db.compute_core_stats()
        groups = self.get_groups(include_ignored=True)
        tier_counts = {"all": 0, "exact": 0, "identical": 0, "near": 0, "different": 0, "video": 0}
        pending_count = 0
        selected_groups = 0
        ignored_count = 0
        selected_node_sizes: dict[str, int] = {}
        potential_savings = 0

        for g in groups:
            if g["ignored"]:
                ignored_count += 1
                continue
            tier_counts["all"] += 1
            t = g["tier"]
            if t in tier_counts:
                tier_counts[t] += 1
            potential_savings += g["savings_bytes"]
            if g["selected_count"] > 0:
                selected_groups += 1
            else:
                pending_count += 1
            for it in g["items"]:
                if it.get("selected"):
                    selected_node_sizes[it["node_id"]] = int(it.get("size") or 0)

        selected_bytes = sum(selected_node_sizes.values())
        return {
            **core_stats,
            "groups_total": tier_counts["all"],
            "groups_by_tier": tier_counts,
            "groups_pending": pending_count,
            "groups_reviewed": selected_groups + ignored_count,
            "groups_selected": selected_groups,
            "groups_ignored": ignored_count,
            "selected_count": len(selected_node_sizes),
            "selected_bytes": selected_bytes,
            "selected_human": format_size(selected_bytes),
            "potential_savings_bytes": potential_savings,
            "potential_savings_human": format_size(potential_savings),
            "last_scan_at": self.core_db.get_meta("last_scan_at", ""),
        }
