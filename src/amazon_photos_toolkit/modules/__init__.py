"""Built-in modules registry for Amazon Photos Toolkit."""

from __future__ import annotations

from amazon_photos_toolkit.core.registry import ModuleRegistry
from amazon_photos_toolkit.modules.dedup import DedupModule


def build_default_registry() -> ModuleRegistry:
    """Create a ModuleRegistry pre-populated with all built-in toolkit modules."""
    registry = ModuleRegistry()
    registry.register(DedupModule())
    return registry
