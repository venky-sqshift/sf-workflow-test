"""Adapter registry resolves names → instances correctly."""

from __future__ import annotations

from workflow_intel.adapters.generic_web import GenericWebAdapter
from workflow_intel.adapters.registry import get_adapter, list_adapters
from workflow_intel.adapters.salesforce_lightning.adapter import (
    SalesforceLightningAdapter,
)


def test_get_adapter_returns_generic_for_known_name() -> None:
    a = get_adapter("generic_web")
    assert isinstance(a, GenericWebAdapter)


def test_get_adapter_returns_salesforce_lightning_for_known_name() -> None:
    a = get_adapter("salesforce_lightning")
    assert isinstance(a, SalesforceLightningAdapter)


def test_get_adapter_falls_back_to_generic_for_unknown_name() -> None:
    a = get_adapter("not-a-real-adapter")
    assert isinstance(a, GenericWebAdapter)


def test_list_adapters_includes_known_names() -> None:
    names = list_adapters()
    assert "generic_web" in names
    assert "salesforce_lightning" in names
    assert names == sorted(names)
