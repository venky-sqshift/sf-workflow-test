"""Rebind engine — replace synthetic refs in SemanticActions with reconciled
DomainModel facts when it is safe to do so.

Inputs:
  - one DomainModelVersion
  - all SemanticAction artifacts under <project>/semantic_actions/

Outputs:
  - rebound SemanticAction artifacts under
    <project>/semantic_actions_rebound/sa_<new_id>.json
  - one RebindManifest under <project>/rebinds/<rebind_id>.json
  - zero or more new AmbiguityItems under <project>/ambiguities/

Safety rules — auto-rebind only when:
  1. The action's entity_ref.entity_id is present in the DomainModel.
  2. The matched entity has either:
       - state == CONFIRMED, or
       - observation_count >= REBIND_MIN_OBSERVATIONS
  3. (For field rebinding) the matched field is on the same entity AND
     its observation_count >= REBIND_MIN_OBSERVATIONS.

When the matched entity is missing or unsafe, the action is left
unchanged. When multiple plausible matches exist (deferred case for
v0.7b — happens once we have non-synthetic facts), a
MULTIPLE_CANDIDATE_BINDINGS ambiguity is emitted instead of guessing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.common.clock import now_utc
from workflow_intel.common.errors import LatticeError
from workflow_intel.common.ids import new_run_id
from workflow_intel.discovery.ambiguity_store import AmbiguityStore
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.ambiguity import (
    AmbiguityItem,
    AmbiguityKind,
    AmbiguitySeverity,
    AmbiguityStatus,
)
from workflow_intel.schemas.confidence import ConfidenceBreakdown
from workflow_intel.schemas.domain_model import (
    DomainField,
    DomainModelVersion,
    Entity,
    SchemaState,
)
from workflow_intel.schemas.rebind_manifest import RebindManifest, RebindPair
from workflow_intel.schemas.refs import EntityRef, FieldRef
from workflow_intel.schemas.semantic_action import (
    SemanticAction,
    build_semantic_action,
)

log = logging.getLogger(__name__)

REBIND_MIN_OBSERVATIONS: int = 3
PROVISIONAL_REASONS = {
    "provisional_entity_binding",
    "provisional_field_binding",
}


@dataclass
class RebindResult:
    manifest: RebindManifest
    manifest_path: Path
    rebound_paths: list[Path] = field(default_factory=list)
    ambiguity_paths: list[Path] = field(default_factory=list)


class RebindEngine:
    def __init__(
        self,
        *,
        project_dir: Path,
        domain_model: DomainModelVersion,
    ) -> None:
        self.project_dir = project_dir
        self.domain_model = domain_model
        self._entities_by_id: dict[str, Entity] = {
            e.entity_id: e for e in domain_model.entities
        }
        self._fields_by_id: dict[str, DomainField] = {
            f.field_id: f for f in domain_model.fields
        }
        # Pre-bucket fields by entity_id so we can detect "multiple matches"
        # by canonical name within an entity.
        self._fields_by_entity: dict[str, list[DomainField]] = {}
        for fld in domain_model.fields:
            self._fields_by_entity.setdefault(fld.entity_id, []).append(fld)

    # ---- entry point --------------------------------------------------------

    def run(self) -> RebindResult:
        started_at = now_utc()
        warnings: list[str] = []
        ambiguities: list[AmbiguityItem] = []
        rebound_pairs: list[RebindPair] = []
        rebound_paths: list[Path] = []

        examined = 0
        rebound = 0
        unchanged = 0
        skipped_unsafe = 0

        sa_dir = self.project_dir / "semantic_actions"
        if not sa_dir.exists():
            raise LatticeError(f"semantic_actions directory not found: {sa_dir}")

        for sa_path in sorted(sa_dir.glob("sa_*.json")):
            examined += 1
            try:
                action = SchemaRegistry.load_path("SemanticAction", sa_path)
            except Exception as e:
                warnings.append(f"{sa_path.name}: load failed: {e}")
                unchanged += 1
                continue
            assert isinstance(action, SemanticAction)

            outcome = self._rebind_one(action, ambiguities)
            if outcome is None:
                unchanged += 1
            elif outcome.skipped_reason is not None:
                skipped_unsafe += 1
            else:
                assert outcome.new_action is not None
                rebound += 1
                path = self._write_rebound(outcome.new_action)
                rebound_paths.append(path)
                rebound_pairs.append(
                    RebindPair(
                        original_id=action.id, rebound_id=outcome.new_action.id
                    )
                )

        # Persist ambiguities first so the manifest can count them.
        amb_store = AmbiguityStore(self.project_dir)
        ambiguity_paths = amb_store.put_many(ambiguities)

        finished_at = now_utc()
        manifest = RebindManifest(
            rebind_id=new_run_id(),
            source_domain_model_id=self.domain_model.id,
            started_at=started_at,
            finished_at=finished_at,
            actions_examined=examined,
            actions_rebound=rebound,
            actions_unchanged=unchanged,
            actions_skipped_unsafe=skipped_unsafe,
            ambiguities_emitted=len(ambiguities),
            rebound_pairs=rebound_pairs,
            warnings=warnings,
        )
        manifest_path = self._write_manifest(manifest)

        log.info(
            "rebind %s: examined=%d rebound=%d unchanged=%d skipped=%d amb=%d",
            manifest.rebind_id,
            examined,
            rebound,
            unchanged,
            skipped_unsafe,
            len(ambiguities),
        )

        return RebindResult(
            manifest=manifest,
            manifest_path=manifest_path,
            rebound_paths=rebound_paths,
            ambiguity_paths=ambiguity_paths,
        )

    # ---- per-action logic ---------------------------------------------------

    def _rebind_one(
        self, action: SemanticAction, ambiguities: list[AmbiguityItem]
    ) -> Optional["_RebindOutcome"]:
        # No entity_ref → nothing to rebind. Treat as unchanged.
        if action.entity_ref is None:
            return None

        target_entity = self._entities_by_id.get(action.entity_ref.entity_id)
        if target_entity is None:
            # Unknown entity in the DM. Leave the action alone.
            return None

        if not _is_safe_to_rebind_entity(target_entity):
            return _RebindOutcome(
                new_action=None, skipped_reason="entity_unsafe"
            )

        target_field: Optional[DomainField] = None
        if action.field_ref is not None:
            target_field = self._fields_by_id.get(action.field_ref.field_id)
            if target_field is None:
                # Field unknown — that's a hard mismatch; skip safely.
                return _RebindOutcome(
                    new_action=None, skipped_reason="field_missing"
                )
            if not _is_safe_to_rebind_field(target_field):
                return _RebindOutcome(
                    new_action=None, skipped_reason="field_unsafe"
                )

            # Multiple-candidate detection: more than one field on this entity
            # carries the same canonical name as the matched field. In v0.7b
            # this never happens (field_id is unique per (entity, label)) but
            # the check is wired so future adapters that share canonical
            # names trigger an ambiguity rather than a silent guess.
            same_label_fields = [
                f
                for f in self._fields_by_entity.get(target_entity.entity_id, [])
                if f.canonical_name == target_field.canonical_name
                and f.field_id != target_field.field_id
            ]
            if same_label_fields:
                ambiguities.append(
                    _make_multi_binding_ambiguity(
                        action=action,
                        target_entity=target_entity,
                        target_field=target_field,
                        competing_fields=same_label_fields,
                        dm_id=self.domain_model.id,
                    )
                )
                return _RebindOutcome(
                    new_action=None, skipped_reason="multi_candidate_binding"
                )

        new_action = _rebind_action(
            action=action, entity=target_entity, field=target_field
        )

        # If nothing changed, the content hash matches and we can skip.
        if new_action.id == action.id:
            return None

        return _RebindOutcome(new_action=new_action, skipped_reason=None)

    # ---- I/O ----------------------------------------------------------------

    def _write_rebound(self, action: SemanticAction) -> Path:
        out = self.project_dir / "semantic_actions_rebound"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{action.id}.json"
        path.write_text(
            canonical_dumps(SchemaRegistry.dump(action)), encoding="utf-8"
        )
        return path

    def _write_manifest(self, manifest: RebindManifest) -> Path:
        out = self.project_dir / "rebinds"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{manifest.rebind_id}.json"
        path.write_text(
            canonical_dumps(SchemaRegistry.dump(manifest)), encoding="utf-8"
        )
        return path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@dataclass
class _RebindOutcome:
    new_action: Optional[SemanticAction]
    skipped_reason: Optional[str]


def _is_safe_to_rebind_entity(entity: Entity) -> bool:
    if entity.state == SchemaState.CONFIRMED:
        return True
    return entity.observation_count >= REBIND_MIN_OBSERVATIONS


def _is_safe_to_rebind_field(field: DomainField) -> bool:
    if field.state == SchemaState.CONFIRMED:
        return True
    return field.observation_count >= REBIND_MIN_OBSERVATIONS


def _rebind_action(
    *,
    action: SemanticAction,
    entity: Entity,
    field: Optional[DomainField],
) -> SemanticAction:
    """Build a new SemanticAction with refreshed entity_ref/field_ref.

    The id is recomputed from the new content. Anchors, evidence, and
    raw_event_ids are preserved exactly.
    """
    assert action.entity_ref is not None

    new_entity_ref = EntityRef(
        canonical_name=entity.canonical_name,
        entity_id=entity.entity_id,
        record_id=action.entity_ref.record_id,
        adapter=entity.adapter or action.entity_ref.adapter,
        confidence=entity.confidence,
        source_rank=entity.source_rank,
    )

    new_field_ref: Optional[FieldRef] = None
    if field is not None:
        new_field_ref = FieldRef(
            entity_id=field.entity_id,
            canonical_name=field.canonical_name,
            field_id=field.field_id,
            data_type=field.data_type,
            confidence=field.confidence,
            source_rank=field.source_rank,
        )

    new_review_reasons = [
        r for r in action.review_reasons if r not in PROVISIONAL_REASONS
    ]
    # If clearing provisional flags leaves no reasons, lift the review bit.
    new_flagged = bool(new_review_reasons)

    new_confidence = ConfidenceBreakdown(
        overall=action.confidence.overall,
        intent=action.confidence.intent,
        entity_binding=entity.confidence,
        field_binding=(
            field.confidence if field is not None else action.confidence.field_binding
        ),
        value_binding=action.confidence.value_binding,
        anchor_resolution=action.confidence.anchor_resolution,
        method=action.confidence.method,
        observations=action.confidence.observations,
    )

    return build_semantic_action(
        sequence_index=action.sequence_index,
        recording_id=action.recording_id,
        timestamp=action.timestamp,
        intent=action.intent,
        confidence=new_confidence,
        entity_ref=new_entity_ref,
        field_ref=new_field_ref,
        value=action.value,
        action_label=action.action_label,
        target_url=action.target_url,
        anchors=list(action.anchors),
        evidence=list(action.evidence),
        raw_event_ids=list(action.raw_event_ids),
        snapshot_before_id=action.snapshot_before_id,
        snapshot_after_id=action.snapshot_after_id,
        interpreter_version=action.interpreter_version,
        llm_call_ids=list(action.llm_call_ids),
        flagged_for_review=new_flagged,
        review_reasons=new_review_reasons,
    )


def _make_multi_binding_ambiguity(
    *,
    action: SemanticAction,
    target_entity: Entity,
    target_field: DomainField,
    competing_fields: list[DomainField],
    dm_id: str,
) -> AmbiguityItem:
    return AmbiguityItem(
        ambiguity_id=new_run_id(),
        kind=AmbiguityKind.MULTIPLE_CANDIDATE_BINDINGS,
        status=AmbiguityStatus.OPEN,
        severity=AmbiguitySeverity.HIGH,
        related_domain_model_id=dm_id,
        related_semantic_action_ids=[action.id],
        related_entity_ids=[target_entity.entity_id],
        related_field_ids=[target_field.field_id]
        + [f.field_id for f in competing_fields],
        summary=(
            f"Action {action.id} could rebind to {len(competing_fields) + 1} "
            f"fields named {target_field.canonical_name!r} on entity "
            f"{target_entity.canonical_name!r}; refusing to guess."
        ),
        details={
            "action_id": action.id,
            "entity_id": target_entity.entity_id,
            "candidates": [
                {
                    "field_id": target_field.field_id,
                    "name": target_field.canonical_name,
                    "source_rank": target_field.source_rank.value,
                }
            ]
            + [
                {
                    "field_id": f.field_id,
                    "name": f.canonical_name,
                    "source_rank": f.source_rank.value,
                }
                for f in competing_fields
            ],
        },
        created_at=now_utc(),
    )
