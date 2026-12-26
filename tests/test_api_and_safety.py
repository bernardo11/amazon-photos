"""Modular FastAPI endpoint tests, pluggable module registry test, and strict security/safety checks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter
from fastapi.testclient import TestClient
from PIL import Image

from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.registry import BaseModule
from amazon_photos_toolkit.core.web import create_app
from amazon_photos_toolkit.modules import build_default_registry


class MockAmazonClient:
    """Mock client tracking only trash() and restore() calls."""

    def __init__(self, trash_status: int = 200) -> None:
        self.trashed: list[list[str]] = []
        self.restored: list[list[str]] = []
        self.trash_status = trash_status

    def move_to_trash(self, node_ids: list[str]) -> list[dict[str, Any]]:
        self.trashed.append(list(node_ids))
        return [{"status_code": self.trash_status}]

    def restore_from_trash(self, node_ids: list[str]) -> dict[str, Any]:
        self.restored.append(list(node_ids))
        return {"status_code": 200}

    async def download_single_thumbnail(self, node_id: str, out_path: Path, width: int = 1200) -> Path | None:
        return None  # Simulate offline fallback to 384px


class DummyStorageModule(BaseModule):
    """Test plugin proving new modules mount cleanly without modifying core/web.py."""

    id = "storage_demo"
    name = "Storage Demo"
    name_pt = "Demo Armazenamento"
    description = "Dummy module for registry verification."
    description_pt = "Módulo de teste."
    icon = "▤"
    order = 20

    def get_router(self, ctx: AppContext) -> APIRouter:
        router = APIRouter()

        @router.get("/ping")
        def ping() -> dict[str, Any]:
            return {"pong": True, "media_count": ctx.core_db.count_media()}

        return router

    def get_summary(self, ctx: AppContext) -> dict[str, Any]:
        return {"items_indexed": ctx.core_db.count_media()}


def _extract_token(html: str) -> str:
    match = re.search(r'<meta\s+name="toolkit-token"\s+content="([^"]+)"', html)
    assert match is not None, "Expected toolkit-token meta tag in index HTML"
    return match.group(1)


def test_modular_fastapi_endpoints_and_workflow(tmp_path: Path) -> None:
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
    with TestClient(app, base_url="http://127.0.0.1") as client:
        # Core shell, token extraction & security headers
        idx_resp = client.get("/")
        assert idx_resp.status_code == 200
        assert idx_resp.headers["x-frame-options"] == "DENY"
        assert idx_resp.headers["x-content-type-options"] == "nosniff"
        assert idx_resp.headers["cross-origin-resource-policy"] == "same-origin"
        assert "frame-ancestors 'none'" in idx_resp.headers["content-security-policy"]
        token = _extract_token(idx_resp.text)
        auth_headers = {"X-Toolkit-Token": token}

        # OpenAPI docs disabled by default
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404

        # DNS rebinding Host guard & CSRF / Origin guard
        assert client.get("/api/core/stats", headers={"Host": "evil.example.com"}).status_code == 400
        assert client.get("/api/core/stats", headers={"Origin": "https://evil.example.com"}).status_code == 403
        assert client.post("/api/modules/dedup/selections/bulk", json={"preset": "safe"}).status_code == 403

        # Modular ES assets
        assert client.get("/static/shell.js").status_code == 200
        assert client.get("/modules/dedup/static/module.js").status_code == 200
        assert client.get("/modules/dedup/static/i18n.js").status_code == 200
        assert client.get("/modules/dedup/static/comparator.js").status_code == 200

        mods = client.get("/api/core/modules").json()
        assert len(mods["modules"]) == 1
        assert mods["modules"][0]["id"] == "dedup"
        assert mods["modules"][0]["summary"]["groups_total"] == 1

        core_stats = client.get("/api/core/stats").json()
        assert core_stats["total_photos"] == 2

        # Dedup module endpoints + pagination
        stats = client.get("/api/modules/dedup/stats").json()
        assert stats["groups_total"] == 1

        grps = client.get("/api/modules/dedup/groups?tier=exact&sort=savings&q=holiday&limit=10&offset=0").json()
        assert grps["count"] == 1
        gid = grps["groups"][0]["group_id"]

        # Invalid preset rejected by Pydantic Literal (422)
        assert client.post(
            "/api/modules/dedup/selections/bulk",
            json={"preset": "invalid"},
            headers=auth_headers,
        ).status_code == 422

        # Thumbnail endpoint hardening: valid HD fallback, invalid width (422), unknown node (404), invalid chars (400)
        thumb_resp = client.get("/api/core/thumb/n1?width=1200")
        assert thumb_resp.status_code == 200
        assert thumb_resp.headers["content-type"] == "image/jpeg"
        assert client.get("/api/core/thumb/n1?width=500").status_code == 422
        assert client.get("/api/core/thumb/unknown_node?width=384").status_code == 404
        assert client.get("/api/core/thumb/C:evil?width=384").status_code == 400

        # Selection & export
        res = client.post(
            "/api/modules/dedup/selections",
            json={"items": [{"node_id": "n2", "selected": True, "group_id": gid}]},
            headers=auth_headers,
        )
        assert res.status_code == 200
        assert res.json()["stats"]["selected_count"] == 1

        exp = client.get("/api/modules/dedup/export").json()
        assert exp["node_ids"] == ["n2"]

        # Ignore & unignore
        assert client.post(f"/api/modules/dedup/groups/{gid}/ignore", headers=auth_headers).status_code == 200
        assert client.get("/api/modules/dedup/groups?status=ignored").json()["count"] == 1
        assert client.delete(f"/api/modules/dedup/groups/{gid}/ignore", headers=auth_headers).status_code == 200

        # Re-select via bulk safe preset
        bulk = client.post(
            "/api/modules/dedup/selections/bulk",
            json={"preset": "safe"},
            headers=auth_headers,
        ).json()
        assert bulk["stats"]["selected_count"] == 1

        # Reject unknown node_ids on trash
        unknown_trash = client.post(
            "/api/core/trash",
            json={"node_ids": ["nonexistent_id"], "module_id": "dedup", "confirm": "SIM", "dry_run": False},
            headers=auth_headers,
        )
        assert unknown_trash.status_code == 400

        # Core centralized Trash requires confirmation "SIM" unless dry_run=True
        dry = client.post(
            "/api/core/trash",
            json={"node_ids": ["n2"], "module_id": "dedup", "confirm": "", "dry_run": True},
            headers=auth_headers,
        ).json()
        assert dry["dry_run"] is True
        assert dry["count"] == 1
        assert mock_client.trashed == []

        bad = client.post(
            "/api/core/trash",
            json={"node_ids": ["n2"], "module_id": "dedup", "confirm": "NO", "dry_run": False},
            headers=auth_headers,
        )
        assert bad.status_code == 400

        real = client.post(
            "/api/core/trash",
            json={"node_ids": ["n2"], "module_id": "dedup", "confirm": "SIM", "dry_run": False},
            headers=auth_headers,
        ).json()
        assert real["ok"] is True
        assert mock_client.trashed == [["n2"]]
        run_id = real["run_id"]

        # Dedup selection cleared via on_nodes_trashed hook
        assert client.get("/api/modules/dedup/selected-ids").json()["node_ids"] == []

        # Core Audit & Restore
        audit = client.get("/api/core/audit").json()
        assert len(audit["runs"]) == 1
        assert audit["runs"][0]["run_id"] == run_id
        assert audit["runs"][0]["module_id"] == "dedup"

        restored = client.post(
            f"/api/core/restore/{run_id}",
            json={"confirm": "SIM", "dry_run": False},
            headers=auth_headers,
        ).json()
        assert restored["ok"] is True
        assert mock_client.restored == [["n2"]]


def test_custom_module_registration(tmp_path: Path) -> None:
    """Verify a new module plugs into /api/core/modules and /api/modules/<id> with zero core edits."""
    registry = build_default_registry()
    registry.register(DummyStorageModule())

    app = create_app(data_dir=tmp_path, registry=registry)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        mods = client.get("/api/core/modules").json()["modules"]
        mod_ids = [m["id"] for m in mods]
        assert mod_ids == ["dedup", "storage_demo"]

        ping = client.get("/api/modules/storage_demo/ping").json()
        assert ping == {"pong": True, "media_count": 0}


def test_safety_no_permanent_delete_in_package() -> None:
    """Guarantee that ap.delete() / self.delete() is NEVER referenced and SafeAmazonPhotos has no delete attr."""
    from amazon_photos_toolkit.core.client import SafeAmazonPhotos

    assert not hasattr(SafeAmazonPhotos, "delete"), "SafeAmazonPhotos must NOT expose delete()"

    src_root = Path(__file__).resolve().parent.parent / "src" / "amazon_photos_toolkit"
    forbidden = re.compile(r"\b(ap|_ap|self|client)\s*\.\s*delete\s*\(")
    for py_file in src_root.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        match = forbidden.search(content)
        assert match is None, f"Forbidden permanent delete call found in {py_file}: {match.group(0)}"
