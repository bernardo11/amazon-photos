"""Core SQLite persistence shared by all Amazon Photos Toolkit modules (`state.db`)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from amazon_photos_toolkit.core.utils import (
    format_size,
    make_pair_key,
    safe_float,
    safe_int,
    safe_str,
    utc_now_iso,
)

__all__ = [
    "CoreStore",
    "extract_capture_day",
    "extract_capture_iso",
    "format_size",
    "make_pair_key",
    "safe_float",
    "safe_int",
    "safe_str",
    "utc_now_iso",
]

_CAPTURE_DATE_COLUMNS = (
    "image.dateTime",
    "contentDate",
    "image.dateTimeOriginal",
    "video.creationDate",
    "createdDate",
    "modifiedDate",
)


def _extract_capture_ts(row: dict[str, Any] | pd.Series, fmt: str) -> str:
    is_dict = isinstance(row, dict)
    for col in _CAPTURE_DATE_COLUMNS:
        val = row.get(col) if is_dict else (row[col] if col in row.index else None)
        if val is not None and not pd.isna(val):
            ts = pd.to_datetime(val, errors="coerce", utc=True)
            if pd.notna(ts):
                return ts.strftime(fmt)
    return ""


def extract_capture_day(row: dict[str, Any] | pd.Series) -> str:
    return _extract_capture_ts(row, "%Y-%m-%d")


def extract_capture_iso(row: dict[str, Any] | pd.Series) -> str:
    return _extract_capture_ts(row, "%Y-%m-%d %H:%M:%S")


class CoreStore:
    """Shared SQLite database (`state.db`) holding catalog media, audit log, and metadata."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_core_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_core_schema(self) -> None:
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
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

                CREATE TABLE IF NOT EXISTS audit_log (
                    run_id TEXT PRIMARY KEY,
                    module_id TEXT NOT NULL DEFAULT 'dedup',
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
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(audit_log)").fetchall()}
            if "module_id" not in cols:
                conn.execute("ALTER TABLE audit_log ADD COLUMN module_id TEXT NOT NULL DEFAULT 'dedup'")

    # --- Meta ---

    def set_meta(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_meta(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else default

    # --- Media Nodes ---

    def count_media(self, include_trashed: bool = False) -> int:
        sql = "SELECT COUNT(*) AS c FROM media_nodes"
        if not include_trashed:
            sql += " WHERE trashed = 0"
        with self.connect() as conn:
            return int(conn.execute(sql).fetchone()["c"])

    def sum_media_bytes(self, node_ids: list[str]) -> int:
        """Return total size in bytes for a batch of node_ids in a single query."""
        if not node_ids:
            return 0
        total = 0
        # Chunk into groups of 500 to stay safely below SQLite's parameter limit
        with self.connect() as conn:
            for start in range(0, len(node_ids), 500):
                chunk = node_ids[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                row = conn.execute(
                    f"SELECT COALESCE(SUM(size), 0) AS total FROM media_nodes WHERE node_id IN ({placeholders})",
                    chunk,
                ).fetchone()
                total += int(row["total"])
        return total

    def upsert_catalog_df(self, df: pd.DataFrame, thumb_dir: Path | None = None) -> int:
        """Upsert rows from a catalog DataFrame while preserving cached phash and sharpness_score."""
        if df is None or df.empty:
            return 0

        now = utc_now_iso()
        records: list[tuple[Any, ...]] = []
        for row in df.to_dict("records"):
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
                width = safe_int(row.get("video.width") if "video.width" in row else row.get("width"))
                height = safe_int(row.get("video.height") if "video.height" in row else row.get("height"))
                duration = safe_float(row.get("video.duration") if "video.duration" in row else row.get("duration"))
            else:
                width = safe_int(row.get("image.width") if "image.width" in row else row.get("width"))
                height = safe_int(row.get("image.height") if "image.height" in row else row.get("height"))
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

        with self.connect() as conn:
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
        with self.connect() as conn:
            rows = conn.execute(f"SELECT * FROM media_nodes{where}", params).fetchall()
            return [dict(r) for r in rows]

    def get_media_node(self, node_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM media_nodes WHERE node_id=?", (node_id,)).fetchone()
            return dict(row) if row else None

    def get_trashed_node_ids(self) -> set[str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT node_id FROM media_nodes WHERE trashed = 1").fetchall()
            return {str(r["node_id"]) for r in rows}

    def update_visual_features(
        self,
        updates: list[tuple[str, str | None, float | None, str | None]],
    ) -> None:
        """Batch update (node_id, phash, sharpness_score, thumb_path)."""
        if not updates:
            return
        now = utc_now_iso()
        with self.connect() as conn:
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
        with self.connect() as conn:
            conn.executemany(
                "UPDATE media_nodes SET trashed=?, updated_at=? WHERE node_id=?",
                [(flag, now, nid) for nid in node_ids],
            )

    # --- Audit Log ---

    def record_audit_run(
        self,
        action: str,
        node_ids: list[str],
        total_bytes: int = 0,
        status: str = "completed",
        notes: str = "",
        run_id: str | None = None,
        module_id: str = "core",
    ) -> str:
        rid = run_id or f"run-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log (
                    run_id, module_id, action, created_at, node_count, total_bytes,
                    node_ids_json, status, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    module_id,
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
        with self.connect() as conn:
            conn.execute(
                "UPDATE audit_log SET status='restored', restored_at=? WHERE run_id=?",
                (now, run_id),
            )

    def get_audit_run(self, run_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM audit_log WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["node_ids"] = json.loads(d["node_ids_json"])
            d["total_human"] = format_size(d["total_bytes"])
            return d

    def list_audit_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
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

    # --- Core Stats ---

    def compute_core_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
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
            total_bytes = int(
                conn.execute(
                    "SELECT COALESCE(SUM(size), 0) AS s FROM media_nodes WHERE trashed=0"
                ).fetchone()["s"]
            )
            audit_count = int(conn.execute("SELECT COUNT(*) AS c FROM audit_log").fetchone()["c"])

        return {
            "total_photos": total_photos,
            "total_videos": total_videos,
            "total_media": total_photos + total_videos,
            "total_bytes": total_bytes,
            "total_human": format_size(total_bytes),
            "audit_runs": audit_count,
            "last_sync_at": self.get_meta("last_sync_at") or self.get_meta("last_scan_at", ""),
        }
