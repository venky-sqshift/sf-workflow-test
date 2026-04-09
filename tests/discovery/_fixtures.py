"""Shared fixtures for discovery tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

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
    SemanticAction,
    build_semantic_action,
)

BASE_TS = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)
RECORDING_ID = "01HXYZ0123456789ABCDEFGHJK"


def confidence(method: str = "heuristic") -> ConfidenceBreakdown:
    return ConfidenceBreakdown(
        overall=0.85,
        intent=0.85,
        entity_binding=0.30,
        field_binding=0.30,
        value_binding=0.50,
        anchor_resolution=0.80,
        method=method,  # type: ignore[arg-type]
        observations=1,
    )


def ev_ref() -> EvidenceRef:
    return EvidenceRef(blob_id="ev_" + "0" * 32, kind="RAW_EVENT")


def anchor():
    return synthetic_url_anchor("https://example.com/app", observed_at=BASE_TS)


def make_entity_ref(
    *,
    canonical: str = "example.com/app",
    adapter: str = "generic_web",
    source_rank: SourceRank = SourceRank.S4_LLM_INFERENCE,
    confidence_value: float = 0.30,
) -> EntityRef:
    eid = compute_id("Entity", {"synthetic": canonical, "adapter": adapter})
    return EntityRef(
        canonical_name=canonical,
        entity_id=eid,
        adapter=adapter,
        confidence=confidence_value,
        source_rank=source_rank,
    )


def make_field_ref(
    entity: EntityRef,
    *,
    label: str,
    data_type: TypedValueKind = TypedValueKind.STRING,
    source_rank: SourceRank = SourceRank.S4_LLM_INFERENCE,
) -> FieldRef:
    fid = compute_id("Field", {"entity": entity.entity_id, "label": label})
    return FieldRef(
        entity_id=entity.entity_id,
        canonical_name=label,
        field_id=fid,
        data_type=data_type,
        confidence=0.30,
        source_rank=source_rank,
    )


def make_set_field_action(
    *,
    sequence_index: int,
    entity_ref: EntityRef,
    field_ref: FieldRef,
    value: str,
    timestamp: Optional[datetime] = None,
) -> SemanticAction:
    ts = timestamp or (BASE_TS + timedelta(seconds=sequence_index))
    return build_semantic_action(
        sequence_index=sequence_index,
        recording_id=RECORDING_ID,
        timestamp=ts,
        intent=Intent.SET_FIELD,
        confidence=confidence(),
        entity_ref=entity_ref,
        field_ref=field_ref,
        value=TypedValue(kind=TypedValueKind.STRING, raw=value, normalized=value),
        anchors=[anchor()],
        evidence=[ev_ref()],
        raw_event_ids=["rv_" + "0" * 32],
        interpreter_version="0.6.1",
    )


def make_navigate_action(
    *,
    sequence_index: int,
    url: str,
    timestamp: Optional[datetime] = None,
) -> SemanticAction:
    ts = timestamp or (BASE_TS + timedelta(seconds=sequence_index))
    return build_semantic_action(
        sequence_index=sequence_index,
        recording_id=RECORDING_ID,
        timestamp=ts,
        intent=Intent.NAVIGATE,
        confidence=confidence(),
        target_url=url,
        anchors=[anchor()],
        evidence=[ev_ref()],
        raw_event_ids=["rv_" + "0" * 32],
        interpreter_version="0.6.1",
    )
