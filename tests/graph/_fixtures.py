"""Shared fixtures for graph tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from workflow_intel.interpreter.anchor_extraction import synthetic_url_anchor
from workflow_intel.schemas.confidence import ConfidenceBreakdown
from workflow_intel.schemas.refs import EvidenceRef
from workflow_intel.schemas.semantic_action import (
    Intent,
    SemanticAction,
    build_semantic_action,
)

from tests.discovery._fixtures import (
    BASE_TS,
    RECORDING_ID,
    confidence,
    ev_ref,
    make_entity_ref,
    make_field_ref,
    make_navigate_action,
    make_set_field_action,
)


def anchor():
    return synthetic_url_anchor("https://example.com/app", observed_at=BASE_TS)


def make_submit_action(
    *,
    sequence_index: int,
    entity_ref,
    label: str = "Save",
    timestamp: Optional[datetime] = None,
) -> SemanticAction:
    ts = timestamp or (BASE_TS + timedelta(seconds=sequence_index))
    return build_semantic_action(
        sequence_index=sequence_index,
        recording_id=RECORDING_ID,
        timestamp=ts,
        intent=Intent.SUBMIT,
        confidence=confidence(),
        entity_ref=entity_ref,
        action_label=label,
        anchors=[anchor()],
        evidence=[ev_ref()],
        raw_event_ids=["rv_" + "0" * 32],
        interpreter_version="0.6.1",
    )


__all__ = [
    "BASE_TS",
    "RECORDING_ID",
    "anchor",
    "confidence",
    "ev_ref",
    "make_entity_ref",
    "make_field_ref",
    "make_navigate_action",
    "make_set_field_action",
    "make_submit_action",
]
