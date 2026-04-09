"""Interpreter pipeline — orchestrates RawTrace → SemanticAction[] + manifest.

Pipeline stages (in order, per RawTrace):
  1. Persist the trace as an evidence blob so every produced SemanticAction
     has a stable fallback evidence ref.
  2. Bundle raw events into candidate user actions.
  3. For each bundle: classify intent, extract anchors, build a typed
     SemanticAction (with provisional entity/field bindings where required
     by the schema's intent matrix).
  4. Persist all SemanticAction artifacts and one InterpretationManifest.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.common.clock import now_utc
from workflow_intel.common.errors import LatticeError
from workflow_intel.common.hash_utils import compute_id
from workflow_intel.common.ids import new_run_id
from workflow_intel.evidence.store import EvidenceStore
from workflow_intel.interpreter import INTERPRETER_VERSION
from workflow_intel.interpreter.anchor_extraction import (
    extract_anchors,
    synthetic_url_anchor,
)
from workflow_intel.interpreter.bundling import Bundle, bundle_events
from workflow_intel.interpreter.intent_classifier import (
    ClassifiedAction,
    classify_bundle,
)
from workflow_intel.interpreter.llm_gateway import LLMGateway
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.anchors import Anchor
from workflow_intel.schemas.confidence import ConfidenceBreakdown
from workflow_intel.schemas.interpretation import (
    INTERPRETATION_SCHEMA_VERSION,
    InterpretationManifest,
)
from workflow_intel.schemas.primitives import SourceRank, TypedValue, TypedValueKind
from workflow_intel.schemas.raw_trace import RawEvent, RawTrace
from workflow_intel.schemas.refs import EntityRef, EvidenceRef, FieldRef
from workflow_intel.schemas.semantic_action import (
    Intent,
    SemanticAction,
    build_semantic_action,
)

log = logging.getLogger(__name__)


@dataclass
class InterpretationResult:
    manifest: InterpretationManifest
    actions: list[SemanticAction]
    action_paths: list[Path]
    manifest_path: Path


_NEEDS_ENTITY = {
    Intent.OPEN_RECORD,
    Intent.SET_FIELD,
    Intent.PICK_OPTION,
    Intent.TOGGLE,
    Intent.SEARCH,
    Intent.CLICK_ACTION,
    Intent.SUBMIT,
    Intent.OPEN_RELATED,
}
_NEEDS_FIELD = {Intent.SET_FIELD, Intent.PICK_OPTION, Intent.TOGGLE}
_NEEDS_VALUE = {Intent.SET_FIELD, Intent.PICK_OPTION, Intent.TOGGLE, Intent.SEARCH}
_NEEDS_ACTION_LABEL = {
    Intent.CLICK_ACTION,
    Intent.SUBMIT,
    Intent.CONFIRM,
    Intent.DISMISS,
}


class InterpreterPipeline:
    def __init__(
        self, *, evidence_store: EvidenceStore, gateway: LLMGateway
    ) -> None:
        self.evidence = evidence_store
        self.gateway = gateway

    def run(self, raw_trace: RawTrace, *, project_dir: Path) -> InterpretationResult:
        started_at = now_utc()
        warnings: list[str] = []

        # Stage 1: persist the trace as an evidence blob.
        trace_dump = SchemaRegistry.dump(raw_trace)
        trace_blob = self.evidence.put_json(trace_dump, kind="RAW_TRACE")
        trace_fallback_ref = EvidenceRef(blob_id=trace_blob.blob_id, kind="RAW_EVENT")

        # Stage 2: bundle.
        bundling = bundle_events(raw_trace)
        warnings.extend(bundling.warnings)
        if bundling.dropped_orphan_network:
            warnings.append(
                f"dropped {bundling.dropped_orphan_network} orphan network event(s)"
            )

        # Stage 3: classify and build.
        actions: list[SemanticAction] = []
        flagged_count = 0
        counts: dict[str, int] = {}
        for idx, bundle in enumerate(bundling.bundles):
            try:
                classified = classify_bundle(bundle, self.gateway)
            except Exception as e:
                warnings.append(f"bundle {bundle.bundle_id}: classify failed: {e}")
                continue
            try:
                action = self._build_action(
                    bundle=bundle,
                    classified=classified,
                    sequence_index=idx,
                    raw_trace=raw_trace,
                    trace_fallback_ref=trace_fallback_ref,
                )
            except LatticeError as e:
                warnings.append(f"bundle {bundle.bundle_id}: build failed: {e}")
                continue
            if action is None:
                warnings.append(
                    f"bundle {bundle.bundle_id}: skipped (insufficient anchors/url)"
                )
                continue
            actions.append(action)
            if action.flagged_for_review:
                flagged_count += 1
            counts[action.intent.value] = counts.get(action.intent.value, 0) + 1

        finished_at = now_utc()

        # Stage 4: persist.
        action_paths = self._write_actions(actions, project_dir)
        manifest = InterpretationManifest(
            schema_version=INTERPRETATION_SCHEMA_VERSION,
            interpretation_id=new_run_id(),
            raw_trace_id=raw_trace.id,
            recording_id=raw_trace.recording_id,
            semantic_action_ids=[a.id for a in actions],
            started_at=started_at,
            finished_at=finished_at,
            interpreter_version=INTERPRETER_VERSION,
            llm_model_id=self.gateway.llm_model_id,
            prompt_version="v1",
            warnings=warnings,
            counts_by_intent=counts,
            llm_call_ids=self.gateway.call_ids,
            raw_event_count=len(raw_trace.events),
            bundled_action_count=len(bundling.bundles),
            flagged_for_review_count=flagged_count,
        )
        manifest_path = self._write_manifest(manifest, project_dir)

        return InterpretationResult(
            manifest=manifest,
            actions=actions,
            action_paths=action_paths,
            manifest_path=manifest_path,
        )

    def _build_action(
        self,
        *,
        bundle: Bundle,
        classified: ClassifiedAction,
        sequence_index: int,
        raw_trace: RawTrace,
        trace_fallback_ref: EvidenceRef,
    ) -> Optional[SemanticAction]:
        primary = bundle.primary
        timestamp = primary.timestamp

        # Anchor resolution: extract candidates, drop any with empty/None
        # payloads (which would be valid by schema regex but useless at
        # replay time), and fall back to a synthetic URL anchor if nothing
        # usable remains. The SemanticAction contract requires at least
        # one anchor, and replay will refuse to act on an empty payload,
        # so this filter is load-bearing.
        anchors: list[Anchor] = extract_anchors(primary.target, observed_at=timestamp)
        anchors = [a for a in anchors if a.payload]
        if not anchors:
            anchors = [synthetic_url_anchor(primary.url, observed_at=timestamp)]

        evidence: list[EvidenceRef] = [trace_fallback_ref] + list(bundle.evidence_refs)

        raw_event_ids = [
            _raw_event_id(raw_trace.id, raw_trace.events[i])
            for i in bundle.raw_event_indices
        ]
        if not raw_event_ids:
            return None

        intent = classified.intent
        review_reasons = list(classified.review_reasons)
        flagged = classified.flagged_for_review

        if intent == Intent.SEARCH and not classified.value_hint:
            intent = Intent.CLICK_ACTION
            review_reasons.append("downgraded_search_no_value")

        entity_ref: Optional[EntityRef] = None
        field_ref: Optional[FieldRef] = None
        value: Optional[TypedValue] = None
        action_label: Optional[str] = None
        target_url: Optional[str] = None

        if intent in _NEEDS_ENTITY:
            entity_ref = _synthetic_entity(primary.url, raw_trace.adapter_name)
            review_reasons.append("provisional_entity_binding")
            flagged = True

        if intent in _NEEDS_FIELD:
            assert entity_ref is not None
            label = (classified.field_label_hint or "unknown_field")[:200]
            field_ref = _synthetic_field(entity_ref, label)
            review_reasons.append("provisional_field_binding")

        if intent in _NEEDS_VALUE:
            value = _typed_value(classified.value_hint)
            if value.kind == TypedValueKind.NULL:
                review_reasons.append("missing_value_hint")
                flagged = True

        if intent in _NEEDS_ACTION_LABEL:
            action_label = (classified.action_label or "(unlabeled)")[:200]

        if intent == Intent.NAVIGATE:
            target_url = primary.url
            if not target_url:
                return None

        confidence = ConfidenceBreakdown(
            overall=min(max(classified.confidence, 0.0), 0.99),
            intent=min(max(classified.confidence, 0.0), 1.0),
            entity_binding=0.30 if intent in _NEEDS_ENTITY else 1.0,
            field_binding=0.30 if intent in _NEEDS_FIELD else 1.0,
            value_binding=(
                0.50
                if (
                    intent in _NEEDS_VALUE
                    and value is not None
                    and value.kind != TypedValueKind.NULL
                )
                else (0.20 if intent in _NEEDS_VALUE else 1.0)
            ),
            anchor_resolution=max(
                (a.observed_stability for a in anchors), default=0.5
            ),
            method="llm" if classified.used_llm else "heuristic",
            observations=1,
        )

        return build_semantic_action(
            sequence_index=sequence_index,
            recording_id=raw_trace.recording_id,
            timestamp=timestamp,
            intent=intent,
            confidence=confidence,
            entity_ref=entity_ref,
            field_ref=field_ref,
            value=value,
            action_label=action_label,
            target_url=target_url,
            anchors=anchors,
            evidence=evidence,
            raw_event_ids=raw_event_ids,
            interpreter_version=INTERPRETER_VERSION,
            llm_call_ids=[classified.llm_call_id] if classified.llm_call_id else [],
            flagged_for_review=flagged,
            review_reasons=review_reasons,
        )

    def _write_actions(
        self, actions: list[SemanticAction], project_dir: Path
    ) -> list[Path]:
        out = project_dir / "semantic_actions"
        out.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for action in actions:
            data = SchemaRegistry.dump(action)
            path = out / f"{action.id}.json"
            path.write_text(canonical_dumps(data), encoding="utf-8")
            paths.append(path)
        return paths

    def _write_manifest(
        self, manifest: InterpretationManifest, project_dir: Path
    ) -> Path:
        out = project_dir / "interpretations"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{manifest.interpretation_id}.json"
        data = SchemaRegistry.dump(manifest)
        path.write_text(canonical_dumps(data), encoding="utf-8")
        return path


# ---------------------------------------------------------------------------
# Synthesis helpers (provisional bindings)
# ---------------------------------------------------------------------------


def _raw_event_id(trace_id: str, event: RawEvent) -> str:
    """Stable id for a raw event slot inside a trace.

    Payload deliberately excludes timestamps and any other non-stable
    field. This makes re-interpretation of the same trace produce
    byte-identical raw_event_ids.
    """
    payload = {
        "trace": trace_id,
        "seq": event.sequence,
        "kind": event.kind.value,
    }
    return compute_id("RawEvent", payload)


def _synthetic_entity(url: Optional[str], adapter: str) -> EntityRef:
    parsed = urlparse(url or "")
    canonical = ((parsed.hostname or "unknown") + (parsed.path or "/"))[:200]
    entity_id = compute_id("Entity", {"synthetic": canonical, "adapter": adapter})
    return EntityRef(
        canonical_name=canonical,
        entity_id=entity_id,
        adapter=adapter,
        confidence=0.30,
        source_rank=SourceRank.S4_LLM_INFERENCE,
    )


def _synthetic_field(entity: EntityRef, label: str) -> FieldRef:
    label = (label or "unknown")[:200]
    field_id = compute_id("Field", {"entity": entity.entity_id, "label": label})
    return FieldRef(
        entity_id=entity.entity_id,
        canonical_name=label,
        field_id=field_id,
        data_type=TypedValueKind.STRING,
        confidence=0.30,
        source_rank=SourceRank.S4_LLM_INFERENCE,
    )


def _typed_value(hint: Optional[str]) -> TypedValue:
    if hint is None or hint == "":
        return TypedValue(kind=TypedValueKind.NULL, raw="")
    return TypedValue(kind=TypedValueKind.STRING, raw=hint, normalized=hint)
