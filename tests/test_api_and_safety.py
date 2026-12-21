"""FastAPI endpoint tests and strict safety invariant verification (no permanent delete)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi.testclient import TestClient
from PIL import Image

from amazon_photos_dedup.web.server import create_app


class MockAmazonClient:
    """Mock client tracking only trash() and restore() calls."""

    def __init__(self) -> None:
        self.trashed: list[list[str]] = []
        self.restored: list[list[str]] = []

    def move_to_trash(self, node_ids: list[str]) -> list[dict[str, Any]]:
        self.trashed.append(list(node_ids))
        return [{"status_code": 200}]

    def restore_from_trash(self, node_ids: list[str]) -> dict[str, Any]:
        self.restored.append(list(node_ids))
        return {"status_code": 200}

    async def download_single_thumbnail(self, node_id: str, out_path: Path, width: int = 1200) -> Path | None:
        return None  # Simulate offline fallback to 384px


def test_fastapi_endpoints_and_workflow(tmp_path: Path) -> None:
    thumbs = tmp_path / "thumbnails"
    thumbs.mkdir()
    Image.new("RGB", (64, 64), color=(100, 150, 200)).save(thumbs / "n1.jpg", format="JPEG")
    Image.new("RGB", (64, 64), color=(100, 150, 200)).save(thumbs / "n2.jpg", format="JPEG")

    df = pd.DataFrame(
        [
            {"id": "n1", "name": "holiday_01.jpg", "contentType": "image/jpeg", "size": 5000, "md5": "dup1", "image.width": 1200, "image.height": 800, "createdDate": "2026-02-01T10:00:00Z"},
            {"id": "n2", "name": "holiday_01_dup.jpg", "contentType": "image/jpeg", "size": 5000, "md5": "dup1", "image.width": 1200, "image.height": 800, "createdDate": "2026-02-02T10:00:00Z"},
        ]
    )
    df.to_parquet(tmp_path / "catalog.parquet", index=False)

    mock_client = MockAmazonClient()
    app = create_app(data_dir=tmp_path, client_factory=lambda: mock_client)
    client = TestClient(app)

    # Index & stats
    assert client.get("/").status_code == 200
    stats = client.get("/api/stats").json()
    assert stats["total_photos"] == 2
    assert stats["groups_total"] == 1

    # Groups listing & search
    grps = client.get("/api/groups?tier=exact&sort=savings&q=holiday").json()
    assert grps["count"] == 1
    gid = grps["groups"][0]["group_id"]

    # Thumbnail HD fallback to 384px local file
    thumb_resp = client.get("/api/thumb/n1?width=1200")
    assert thumb_resp.status_code == 200
    assert thumb_resp.headers["content-type"] == "image/jpeg"

    # Selection & export
    res = client.post(
        "/api/selections",
        json={"items": [{"node_id": "n2", "selected": True, "group_id": gid}]},
    )
    assert res.status_code == 200
    assert res.json()["stats"]["selected_count"] == 1

    exp = client.get("/api/export").json()
    assert exp["node_ids"] == ["n2"]

    # Ignore & unignore
    assert client.post(f"/api/groups/{gid}/ignore").status_code == 200
    assert client.get("/api/groups?status=ignored").json()["count"] == 1
    assert client.delete(f"/api/groups/{gid}/ignore").status_code == 200

    # Re-select via bulk safe preset
    bulk = client.post("/api/selections/bulk", json={"preset": "safe"}).json()
    assert bulk["stats"]["selected_count"] == 1

    # Trash requires confirmation "SIM" unless dry_run=True
    dry = client.post("/api/trash", json={"confirm": "", "dry_run": True}).json()
    assert dry["dry_run"] is True
    assert dry["count"] == 1
    assert mock_client.trashed == []

    bad = client.post("/api/trash", json={"confirm": "NO", "dry_run": False})
    assert bad.status_code == 400

    real = client.post("/api/trash", json={"confirm": "SIM", "dry_run": False}).json()
    assert real["ok"] is True
    assert mock_client.trashed == [["n2"]]
    run_id = real["run_id"]

    # Audit & restore
    audit = client.get("/api/audit").json()
    assert len(audit["runs"]) == 1
    assert audit["runs"][0]["run_id"] == run_id

    restored = client.post(f"/api/restore/{run_id}", json={"confirm": "SIM", "dry_run": False}).json()
    assert restored["ok"] is True
    assert mock_client.restored == [["n2"]]


def test_safety_no_permanent_delete_in_package() -> None:
    """Guarantee that ap.delete() / self.delete() is NEVER referenced anywhere in src/."""
    src_root = Path(__file__).resolve().parent.parent / "src" / "amazon_photos_dedup"
    forbidden = re.compile(r"\b(ap|self|client)\s*\.\s*delete\s*\(")
    for py_file in src_root.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        match = forbidden.search(content)
        assert match is None, f"Forbidden permanent delete call found in {py_file}: {match.group(0)}"
