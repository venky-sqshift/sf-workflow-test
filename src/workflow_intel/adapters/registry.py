"""Adapter registry — name → PlatformAdapter instance.

Used by the recorder CLI (to query `wants_shadow_dom_piercing` and
`is_production`) and by the interpreter pipeline (to query
`stable_attribute_hints`). Keeps a single source of truth for which
adapters exist.
"""

from __future__ import annotations

from typing import Type

from workflow_intel.adapters.base import PlatformAdapter
from workflow_intel.adapters.generic_web import GenericWebAdapter
from workflow_intel.adapters.salesforce_lightning.adapter import (
    SalesforceLightningAdapter,
)

_REGISTRY: dict[str, Type[PlatformAdapter]] = {
    "generic_web": GenericWebAdapter,
    "salesforce_lightning": SalesforceLightningAdapter,
}


def get_adapter(name: str) -> PlatformAdapter:
    """Return an adapter instance for the given name.

    Falls back to GenericWebAdapter if the name is unknown so the CLI
    never crashes on a typo — it just degrades to generic behavior.
    """
    cls = _REGISTRY.get(name) or GenericWebAdapter
    return cls()


def list_adapters() -> list[str]:
    return sorted(_REGISTRY.keys())
