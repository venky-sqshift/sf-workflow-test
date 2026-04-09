"""SalesforceLightningAdapter — production detection, URL parsing, hints."""

from __future__ import annotations

from workflow_intel.adapters.salesforce_lightning.adapter import (
    SalesforceLightningAdapter,
)


def test_wants_shadow_dom_piercing_returns_true() -> None:
    a = SalesforceLightningAdapter()
    assert a.wants_shadow_dom_piercing() is True


def test_stable_attribute_hints_includes_lightning_attrs() -> None:
    a = SalesforceLightningAdapter()
    hints = a.stable_attribute_hints()
    assert "data-aura-id" in hints
    assert "data-recordid" in hints
    assert "lwc-host" in hints


def test_detects_salesforce_lightning_host() -> None:
    a = SalesforceLightningAdapter()
    assert a.detect({"url": "https://acme.lightning.force.com/lightning/o/Account"})
    assert a.detect({"url": "https://acme.my.salesforce.com/lightning/o/Account"})
    assert not a.detect({"url": "https://example.com/foo"})


def test_sandbox_url_is_not_production() -> None:
    a = SalesforceLightningAdapter()
    assert (
        a.is_production("https://acme.sandbox.my.salesforce.com/lightning/o/Account")
        is False
    )


def test_production_url_is_detected() -> None:
    a = SalesforceLightningAdapter()
    assert (
        a.is_production("https://acme.my.salesforce.com/lightning/o/Account") is True
    )


def test_normalize_url_extracts_entity_and_record_id() -> None:
    a = SalesforceLightningAdapter()
    n = a.normalize_url(
        "https://acme.my.salesforce.com/lightning/r/Opportunity/006abc/view"
    )
    assert n is not None
    assert n["entity"] == "Opportunity"
    assert n["record_id"] == "006abc"
