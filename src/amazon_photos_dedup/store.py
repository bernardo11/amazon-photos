"""SQLite state store for incremental scans, review selections, ignored pairs, and audit log."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_pair_key(node_ids: list[str]) -> str:
    """Deterministic key for a pair/group of node IDs."""
    return "|".join(sorted(str(x).strip() for x in node_ids if str(x).strip()))


def safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or pd.isna(val):
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def safe_float(val: Any, default: float | None = None) -> float | None:
    try:
        if val is None or pd.isna(val):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def safe_str(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val)


def extract_capture_day(row: dict[str, Any] | pd.Series) -> str:
    for col in (
        "image.dateTime",
        "contentDate",
        "image.dateTimeOriginal",
        "video.creationDate",
        "createdDate",
        "modifiedDate",
    ):
        val = row.get(col) if isinstance(row, dict) else (row[col] if col in row.index else None)
        if val is not None and not pd.isna(val):
            ts = pd.to_datetime(val, errors="coerce", utc=True)
            if pd.notna(ts):
                return ts.strftime("%Y-%m-%d")
    return ""


def extract_capture_iso(row: dict[str, Any] | pd.Series) -> str:
    for col in (
        "image.dateTime",
        "contentDate",
        "image.dateTimeOriginal",
        "video.creationDate",
        "createdDate",
        "modifiedDate",
    ):
        val = row.get(col) if isinstance(row, dict) else (row[col] if col in row.index else None)
        if val is not None and not pd.isna(val):
            ts = pd.to_datetime(val, errors="coerce", utc=True)
            if pd.notna(ts):
                return ts.strftime("%Y-%m-%d %H:%M:%S")
    return ""


def format_size(num_bytes: Any) -> str:
    try:
        b = float(num_bytes)
    except (TypeError, ValueError):
        return "—"
    if pd.isna(b) or b <= 0:
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {unit}" if unit != "B" else f"{int(b)} B"
        b /= 1024
    return f"{b:.2f} TB"


class DedupStore:
    """SQLite persistence layer (`state.db`) for Amazon Photos Dedup."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS media_nodes (
                    node_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL DEFAULT '',
                    media_type TEXT NOT NULL DEFAULT 'photo',
                    content_type TEXT NOT NULL DEFAULT '',
                    extension TEXT NOT NULL DEFAULT '',
                    size INTEGER NOT NULL DEFAULT 0,
                    md5 TEXT NOT NULL DEFAULT '',
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    duration REAL,
                    capture_date TEXT NOT NULL DEFAULT '',
                    capture_day TEXT NOT NULL DEFAULT '',
                    created_date TEXT NOT NULL DEFAULT '',
                    owner_id TEXT NOT NULL DEFAULT '',
                    phash TEXT,
                    sharpness_score REAL,
                    thumb_path TEXT NOT NULL DEFAULT '',
                    trashed INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_media_md5 ON media_nodes(md5);
                CREATE INDEX IF NOT EXISTS idx_media_day ON media_nodes(capture_day);
                CREATE INDEX IF NOT EXISTS idx_media_type ON media_nodes(media_type);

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

                CREATE TABLE IF NOT EXISTS audit_log (
                    run_id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    node_count INTEGER NOT NULL DEFAULT 0,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    node_ids_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'completed',
                    restored_at TEXT,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    # --- Meta ---

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_meta(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else default

    # --- Media Nodes ---

    def count_media(self, include_trashed: bool = False) -> int:
        sql = "SELECT COUNT(*) AS c FROM media_nodes"
        if not include_trashed:
            sql += " WHERE trashed = 0"
        with self._connect() as conn:
            return int(conn.execute(sql).fetchone()["c"])

    def upsert_catalog_df(self, df: pd.DataFrame, thumb_dir: Path | None = None) -> int:
        """Upsert rows from a catalog DataFrame while preserving cached phash and sharpness_score."""
        if df is None or df.empty:
            return 0

        now = utc_now_iso()
        records: list[tuple[Any, ...]] = []
        for _, row in df.iterrows():
            nid = safe_str(row.get("id") or row.get("node_id"))
            if not nid:
                continue
            content_type = safe_str(row.get("contentType") or row.get("content_type"))
            name = safe_str(row.get("name"))
            ext = safe_str(row.get("extension"))
            if not ext and "." in name:
                ext = Path(name).suffix.lower().lstrip(".")
            ext = ext.upper() if ext else ""

            is_video = content_type.startswith("video/") or ext in {"MP4", "MOV", "AVI", "MKV", "M4V", "3GP"}
            media_type = "video" if is_video else "photo"

            if is_video:
                width = safe_int(row.get("video.width") if "video.width" in row.index else row.get("width"))
                height = safe_int(row.get("video.height") if "video.height" in row.index else row.get("height"))
                duration = safe_float(row.get("video.duration") if "video.duration" in row.index else row.get("duration"))
            else:
                width = safe_int(row.get("image.width") if "image.width" in row.index else row.get("width"))
                height = safe_int(row.get("image.height") if "image.height" in row.index else row.get("height"))
                duration = None

            size = safe_int(row.get("size"))
            md5 = safe_str(row.get("md5") or row.get("contentProperties.md5"))
            capture_date = safe_str(row.get("capture_date")) or extract_capture_iso(row)
            capture_day = safe_str(row.get("capture_day")) or extract_capture_day(row)
            created_date = safe_str(row.get("createdDate") or row.get("created_date"))
            owner_id = safe_str(row.get("ownerId") or row.get("owner_id"))

            thumb_path = ""
            if thumb_dir is not None:
                candidate = thumb_dir / f"{nid}.jpg"
                if candidate.exists() and candidate.stat().st_size > 0:
                    thumb_path = str(candidate)

            records.append(
                (
                    nid,
                    name,
                    media_type,
                    content_type,
                    ext,
                    size,
                    md5,
                    width,
                    height,
                    duration,
                    capture_date,
                    capture_day,
                    created_date,
                    owner_id,
                    thumb_path,
                    now,
                )
            )

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO media_nodes (
                    node_id, name, media_type, content_type, extension, size, md5,
                    width, height, duration, capture_date, capture_day, created_date,
                    owner_id, thumb_path, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    name=excluded.name,
                    media_type=excluded.media_type,
                    content_type=excluded.content_type,
                    extension=excluded.extension,
                    size=excluded.size,
                    md5=excluded.md5,
                    width=excluded.width,
                    height=excluded.height,
                    duration=excluded.duration,
                    capture_date=excluded.capture_date,
                    capture_day=excluded.capture_day,
                    created_date=excluded.created_date,
                    owner_id=excluded.owner_id,
                    thumb_path=CASE WHEN excluded.thumb_path != '' THEN excluded.thumb_path ELSE media_nodes.thumb_path END,
                    updated_at=excluded.updated_at
                """,
                records,
            )
        return len(records)

    def migrate_legacy_parquet(self, parquet_path: Path, thumb_dir: Path | None = None) -> int:
        """Automatically import an existing catalog.parquet if state.db has no media yet."""
        if self.count_media(include_trashed=True) > 0:
            return 0
        if not parquet_path.exists():
            return 0
        df = pd.read_parquet(parquet_path)
        count = self.upsert_catalog_df(df, thumb_dir=thumb_dir)
        self.set_meta("migrated_legacy_parquet", utc_now_iso())
        return count

    def get_media_nodes(
        self,
        media_type: str | None = None,
        include_trashed: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if not include_trashed:
            clauses.append("trashed = 0")
        if media_type:
            clauses.append("media_type = ?")
            params.append(media_type)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM media_nodes{where}", params).fetchall()
            return [dict(r) for r in rows]

    def get_media_node(self, node_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM media_nodes WHERE node_id=?", (node_id,)).fetchone()
            return dict(row) if row else None

    def update_visual_features(
        self,
        updates: list[tuple[str, str | None, float | None, str | None]],
    ) -> None:
        """Batch update (node_id, phash, sharpness_score, thumb_path)."""
        if not updates:
            return
        now = utc_now_iso()
        with self._connect() as conn:
            conn.executemany(
                """
                UPDATE media_nodes
                SET phash = COALESCE(?, phash),
                    sharpness_score = COALESCE(?, sharpness_score),
                    thumb_path = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE thumb_path END,
                    updated_at = ?
                WHERE node_id = ?
                """,
                [(ph, sh, tp, tp, tp, now, nid) for (nid, ph, sh, tp) in updates],
            )

    def mark_nodes_trashed(self, node_ids: list[str], trashed: bool = True) -> None:
        if not node_ids:
            return
        flag = 1 if trashed else 0
        now = utc_now_iso()
        with self._connect() as conn:
            conn.executemany(
                "UPDATE media_nodes SET trashed=?, updated_at=? WHERE node_id=?",
                [(flag, now, nid) for nid in node_ids],
            )

    # --- Duplicate Groups ---

    def replace_groups(self, groups: list[dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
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

    def get_groups(self, include_ignored: bool = True) -> list[dict[str, Any]]:
        ignored_keys = self.get_ignored_keys()
        selections = self.get_selections_map()
        trashed_ids = self.get_trashed_node_ids()

        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM duplicate_groups").fetchall()

        result: list[dict[str, Any]] = []
        for r in rows:
            items = json.loads(r["items_json"])
            # Filter out items that were already moved to trash
            active_items = [it for it in items if it.get("node_id") not in trashed_ids]
            if len(active_items) < 2:
                continue

            pair_key = r["pair_key"] or make_pair_key([it["node_id"] for it in active_items])
            is_ignored = pair_key in ignored_keys
            if not include_ignored and is_ignored:
                continue

            selected_count = 0
            for it in active_items:
                nid = it["node_id"]
                is_sel = selections.get(nid) == "trash"
                it["selected"] = is_sel
                if is_sel:
                    selected_count += 1

            status = "ignored" if is_ignored else ("selected" if selected_count > 0 else "pending")
            result.append(
                {
                    "group_id": r["group_id"],
                    "type": r["group_type"],
                    "tier": r["tier"],
                    "reason": r["reason"],
                    "day": r["day"],
                    "max_dist": int(r["max_dist"]),
                    "savings_bytes": int(r["savings_bytes"]),
                    "savings_human": format_size(r["savings_bytes"]),
                    "pair_key": pair_key,
                    "ignored": is_ignored,
                    "status": status,
                    "selected_count": selected_count,
                    "items": active_items,
                }
            )
        return result

    def get_trashed_node_ids(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT node_id FROM media_nodes WHERE trashed = 1").fetchall()
            return {str(r["node_id"]) for r in rows}

    # --- Ignored Pairs ---

    def get_ignored_keys(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT pair_key FROM ignored_pairs").fetchall()
            return {str(r["pair_key"]) for r in rows}

    def ignore_group(self, group_id: str, node_ids: list[str], reason: str = "not_duplicate") -> str:
        pair_key = make_pair_key(node_ids)
        now = utc_now_iso()
        with self._connect() as conn:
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
            # Clear any trash selections on ignored nodes
            conn.executemany(
                "DELETE FROM selections WHERE node_id=?",
                [(nid,) for nid in node_ids],
            )
        return pair_key

    def unignore_group(self, pair_key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM ignored_pairs WHERE pair_key=?", (pair_key,))

    # --- Selections ---

    def get_selections_map(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT node_id, action FROM selections").fetchall()
            return {str(r["node_id"]): str(r["action"]) for r in rows}

    def get_selected_trash_ids(self) -> list[str]:
        with self._connect() as conn:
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
        with self._connect() as conn:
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
        """Batch update list of (node_id, selected, group_id)."""
        now = utc_now_iso()
        to_add = [(nid, gid, now) for nid, sel, gid in items if sel]
        to_remove = [(nid,) for nid, sel, _ in items if not sel]
        with self._connect() as conn:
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
        with self._connect() as conn:
            conn.execute("DELETE FROM selections")

    # --- Audit Log ---

    def record_audit_run(
        self,
        action: str,
        node_ids: list[str],
        total_bytes: int = 0,
        status: str = "completed",
        notes: str = "",
        run_id: str | None = None,
    ) -> str:
        rid = run_id or f"run-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log (
                    run_id, action, created_at, node_count, total_bytes,
                    node_ids_json, status, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    action,
                    now,
                    len(node_ids),
                    int(total_bytes),
                    json.dumps(node_ids),
                    status,
                    notes,
                ),
            )
        return rid

    def mark_audit_restored(self, run_id: str) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE audit_log SET status='restored', restored_at=? WHERE run_id=?",
                (now, run_id),
            )

    def get_audit_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM audit_log WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["node_ids"] = json.loads(d["node_ids_json"])
            d["total_human"] = format_size(d["total_bytes"])
            return d

    def list_audit_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        runs = []
        for r in rows:
            d = dict(r)
            d["node_ids"] = json.loads(d["node_ids_json"])
            d["total_human"] = format_size(d["total_bytes"])
            runs.append(d)
        return runs

    # --- Stats ---

    def compute_stats(self) -> dict[str, Any]:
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
        with self._connect() as conn:
            total_photos = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM media_nodes WHERE media_type='photo' AND trashed=0"
                ).fetchone()["c"]
            )
            total_videos = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM media_nodes WHERE media_type='video' AND trashed=0"
                ).fetchone()["c"]
            )
            audit_count = int(conn.execute("SELECT COUNT(*) AS c FROM audit_log").fetchone()["c"])

        return {
            "total_photos": total_photos,
            "total_videos": total_videos,
            "total_media": total_photos + total_videos,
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
            "audit_runs": audit_count,
            "last_scan_at": self.get_meta("last_scan_at", ""),
        }
