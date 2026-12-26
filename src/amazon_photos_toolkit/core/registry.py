"""BaseModule contract and ModuleRegistry for pluggable Amazon Photos utilities."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import typer
from fastapi import APIRouter

from amazon_photos_toolkit.core.context import AppContext
from amazon_photos_toolkit.core.db import CoreStore


class BaseModule(ABC):
    """Contract implemented by every utility module in Amazon Photos Toolkit."""

    id: str
    name: str
    name_pt: str
    description: str
    description_pt: str
    icon: str = "◆"
    order: int = 100

    def init_db(self, core_db: CoreStore) -> None:
        """Create or migrate module-specific tables in the shared SQLite state.db."""

    def on_startup(self, ctx: AppContext) -> None:
        """Optional hook run when the web app starts (e.g. initial local analysis)."""

    def on_nodes_trashed(self, ctx: AppContext, node_ids: list[str]) -> None:
        """Optional hook invoked after nodes are moved to Recycle Bin via core API."""

    @abstractmethod
    def get_router(self, ctx: AppContext) -> APIRouter:
        """Return FastAPI APIRouter mounted at `/api/modules/{self.id}`."""

    def get_static_dir(self) -> Path | None:
        """Optional directory containing `module.js` / `module.css` served at `/modules/{self.id}/static`."""
        return None

    def get_cli(self) -> typer.Typer | None:
        """Optional Typer sub-application registered as `amazon-photos <self.id> ...`."""
        return None

    def get_summary(self, ctx: AppContext) -> dict[str, Any]:
        """Return lightweight KPI metrics for the main Dashboard card."""
        return {}

    def to_metadata(self, ctx: AppContext | None = None) -> dict[str, Any]:
        has_ui = self.get_static_dir() is not None
        return {
            "id": self.id,
            "name": self.name,
            "name_pt": self.name_pt,
            "description": self.description,
            "description_pt": self.description_pt,
            "icon": self.icon,
            "order": self.order,
            "has_ui": has_ui,
            "entry_js": f"/modules/{self.id}/static/module.js" if has_ui else None,
            "entry_css": f"/modules/{self.id}/static/module.css" if has_ui else None,
            "summary": self.get_summary(ctx) if ctx is not None else {},
        }


class ModuleRegistry:
    """Registry storing and ordering pluggable toolkit modules."""

    def __init__(self) -> None:
        self._modules: dict[str, BaseModule] = {}

    def register(self, module: BaseModule) -> None:
        if module.id in self._modules:
            raise ValueError(f"Module '{module.id}' is already registered.")
        self._modules[module.id] = module

    def get(self, module_id: str) -> BaseModule | None:
        return self._modules.get(module_id)

    def all(self) -> list[BaseModule]:
        return sorted(self._modules.values(), key=lambda m: (m.order, m.id))
