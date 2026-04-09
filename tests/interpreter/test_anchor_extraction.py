"""Anchor extraction strategies."""

from __future__ import annotations

from workflow_intel.interpreter.anchor_extraction import (
    extract_anchors,
    synthetic_url_anchor,
)
from workflow_intel.schemas.anchors import AnchorStrategy
from workflow_intel.schemas.raw_trace import ElementInfo

from tests.interpreter._fixtures import BASE_TS


def test_stable_attrs_anchor_emitted_from_attributes() -> None:
    target = ElementInfo(
        tag="button",
        id="save-btn",
        name="save",
        attributes={"data-aura-id": "btn1", "type": "button"},
    )
    anchors = extract_anchors(target, observed_at=BASE_TS)
    kinds = {a.strategy for a in anchors}
    assert AnchorStrategy.STABLE_ATTRS in kinds
    stable = next(a for a in anchors if a.strategy == AnchorStrategy.STABLE_ATTRS)
    assert "id" in stable.payload["attributes"]
    assert "data-aura-id" in stable.payload["attributes"]


def test_a11y_anchor_emitted_when_role_present() -> None:
    target = ElementInfo(tag="button", role="button", aria_label="Save")
    anchors = extract_anchors(target, observed_at=BASE_TS)
    kinds = {a.strategy for a in anchors}
    assert AnchorStrategy.A11Y_ROLE_NAME in kinds


def test_label_proximity_anchor_emitted_when_aria_label_present() -> None:
    target = ElementInfo(tag="input", aria_label="Account Name")
    anchors = extract_anchors(target, observed_at=BASE_TS)
    kinds = {a.strategy for a in anchors}
    assert AnchorStrategy.LABEL_PROXIMITY in kinds


def test_neighbor_fingerprint_anchor_from_text() -> None:
    target = ElementInfo(tag="button", text="Save Account")
    anchors = extract_anchors(target, observed_at=BASE_TS)
    kinds = {a.strategy for a in anchors}
    assert AnchorStrategy.NEIGHBOR_FINGERPRINT in kinds


def test_no_anchors_for_empty_target() -> None:
    target = ElementInfo(tag="div")
    anchors = extract_anchors(target, observed_at=BASE_TS)
    assert anchors == []


def test_synthetic_url_anchor_always_buildable() -> None:
    a = synthetic_url_anchor("https://example.com/app", observed_at=BASE_TS)
    assert a.strategy == AnchorStrategy.STABLE_ATTRS
    assert a.payload["url"] == "https://example.com/app"
    assert 0.0 <= a.observed_stability <= 1.0
