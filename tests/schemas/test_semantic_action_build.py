"""SemanticAction build helper: id determinism + required-by-intent."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from workflow_intel.common.errors import ContractViolation
from workflow_intel.common.hash_utils import compute_id
from workflow_intel.interpreter.anchor_extraction import synthetic_url_anchor
from workflow_intel.schemas.confidence import ConfidenceBreakdown
from workflow_intel.schemas.primitives import (
    SourceRank,
    TypedValue,
    TypedValueKind,
)
from workflow_intel.schemas.refs import EntityRef, EvidenceRef, FieldRef
from workflow_intel.schemas.semantic_action import (
    Intent,
    build_semantic_action,
)

TS = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)
RECORDING_ID = "01HXYZ0123456789ABCDEFGHJK"


def _conf() -> ConfidenceBreakdown:
    return ConfidenceBreakdown(
        overall=0.9,
        intent=0.9,
        entity_binding=1.0,
        field_binding=1.0,
        value_binding=1.0,
        anchor_resolution=0.8,
        method="heuristic",
        observations=1,
    )


def _anchor():
    return synthetic_url_anchor("https://example.com/app", observed_at=TS)


def _ev_ref():
    return EvidenceRef(blob_id="ev_" + "0" * 32, kind="RAW_EVENT")


def _entity():
    eid = compute_id("Entity", {"x": 1})
    return EntityRef(
        canonical_name="example.com/app",
        entity_id=eid,
        adapter="generic_web",
        confidence=0.3,
        source_rank=SourceRank.S4_LLM_INFERENCE,
    )


def _field(entity):
    fid = compute_id("Field", {"e": entity.entity_id, "f": "Name"})
    return FieldRef(
        entity_id=entity.entity_id,
        canonical_name="Name",
        field_id=fid,
        data_type=TypedValueKind.STRING,
        confidence=0.3,
        source_rank=SourceRank.S4_LLM_INFERENCE,
    )


def _navigate_kwargs():
    return dict(
        sequence_index=0,
        recording_id=RECORDING_ID,
        timestamp=TS,
        intent=Intent.NAVIGATE,
        confidence=_conf(),
        target_url="https://example.com/app",
        anchors=[_anchor()],
        evidence=[_ev_ref()],
        raw_event_ids=["rv_" + "0" * 32],
        interpreter_version="0.6.1",
    )


def test_build_semantic_action_id_is_deterministic() -> None:
    a = build_semantic_action(**_navigate_kwargs())
    b = build_semantic_action(**_navigate_kwargs())
    assert a.id == b.id
    assert a.id.startswith("sa_")


def test_build_semantic_action_passing_id_is_rejected() -> None:
    kwargs = _navigate_kwargs()
    kwargs["id"] = "sa_" + "0" * 32
    with pytest.raises(ContractViolation):
        build_semantic_action(**kwargs)


def test_required_by_intent_enforced_for_set_field() -> None:
    with pytest.raises(ContractViolation):
        build_semantic_action(
            sequence_index=0,
            recording_id=RECORDING_ID,
            timestamp=TS,
            intent=Intent.SET_FIELD,
            confidence=_conf(),
            anchors=[_anchor()],
            evidence=[_ev_ref()],
            raw_event_ids=["rv_" + "0" * 32],
            interpreter_version="0.6.1",
        )


def test_set_field_with_all_required_fields_constructs() -> None:
    entity = _entity()
    field = _field(entity)
    value = TypedValue(kind=TypedValueKind.STRING, raw="Acme", normalized="Acme")
    action = build_semantic_action(
        sequence_index=0,
        recording_id=RECORDING_ID,
        timestamp=TS,
        intent=Intent.SET_FIELD,
        confidence=_conf(),
        entity_ref=entity,
        field_ref=field,
        value=value,
        anchors=[_anchor()],
        evidence=[_ev_ref()],
        raw_event_ids=["rv_" + "0" * 32],
        interpreter_version="0.6.1",
    )
    assert action.intent == Intent.SET_FIELD
    assert action.value.raw == "Acme"
