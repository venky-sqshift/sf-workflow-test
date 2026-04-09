"""Rebind engine: safe rebinding, low-confidence skipping, multi-binding."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.discovery.confidence_engine import score_confidence
from workflow_intel.discovery.rebind import RebindEngine
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.ambiguity import AmbiguityKind
from workflow_intel.schemas.domain_model import (
    DomainField,
    Entity,
    SchemaState,
    build_domain_model_version,
)
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind
from workflow_intel.schemas.semantic_action import SemanticAction

from tests.discovery._fixtures import (
    BASE_TS,
    make_entity_ref,
    make_field_ref,
    make_set_field_action,
)

TS = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)


def _write_action(action: SemanticAction, project: Path) -> Path:
    out = project / "semantic_actions"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{action.id}.json"
    path.write_text(
        canonical_dumps(SchemaRegistry.dump(action)), encoding="utf-8"
    )
    return path


def _stable_entity(entity_id: str, *, observation_count: int = 4) -> Entity:
    conf = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=observation_count,
        is_synthetic=True,
    )
    return Entity(
        entity_id=entity_id,
        canonical_name="example.com/app",
        aliases=[],
        state=SchemaState.CANDIDATE,
        confidence=conf,
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=observation_count,
        provenance_refs=[],
        adapter="generic_web",
        url_pattern="https://example.com/app",
        is_synthetic=True,
    )


def _stable_field(
    field_id: str, entity_id: str, *, observation_count: int = 4
) -> DomainField:
    conf = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=observation_count,
        is_synthetic=True,
    )
    return DomainField(
        field_id=field_id,
        entity_id=entity_id,
        canonical_name="Name",
        aliases=[],
        data_type=TypedValueKind.STRING,
        state=SchemaState.CANDIDATE,
        confidence=conf,
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=observation_count,
        provenance_refs=[],
        is_synthetic=True,
    )


def _dm_with(entities, fields):
    return build_domain_model_version(
        parent_id=None,
        created_at=TS,
        created_by="discovery_v0:test",
        source_interpretation_ids=["01HXYZ0123456789ABCDEFGHJK"],
        source_semantic_action_ids=[],
        entities=entities,
        fields=fields,
        relationships=[],
        warnings=[],
    )


def test_rebind_replaces_entity_when_safe(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()

    entity_ref = make_entity_ref()
    field_ref = make_field_ref(entity_ref, label="Name")
    action = make_set_field_action(
        sequence_index=0,
        entity_ref=entity_ref,
        field_ref=field_ref,
        value="Acme",
    )
    _write_action(action, project)

    dm = _dm_with(
        entities=[_stable_entity(entity_ref.entity_id, observation_count=4)],
        fields=[_stable_field(field_ref.field_id, entity_ref.entity_id)],
    )

    engine = RebindEngine(project_dir=project, domain_model=dm)
    result = engine.run()

    m = result.manifest
    assert m.actions_examined == 1
    assert m.actions_rebound == 1
    assert m.actions_unchanged == 0
    assert m.actions_skipped_unsafe == 0
    assert len(result.rebound_paths) == 1

    # Rebound action lives in the new folder.
    rebound_path = result.rebound_paths[0]
    assert "semantic_actions_rebound" in str(rebound_path)
    new_action = SchemaRegistry.load_path("SemanticAction", rebound_path)
    # provisional review reasons stripped
    assert "provisional_entity_binding" not in new_action.review_reasons
    assert "provisional_field_binding" not in new_action.review_reasons
    # entity_ref now carries Discovery's confidence (not the interpreter's 0.30)
    assert new_action.entity_ref is not None
    assert new_action.entity_ref.confidence > 0.30
    # New id differs from the original
    assert new_action.id != action.id
    # Pair recorded in manifest
    assert m.rebound_pairs[0].original_id == action.id
    assert m.rebound_pairs[0].rebound_id == new_action.id


def test_rebind_leaves_action_unchanged_when_observations_too_low(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()

    entity_ref = make_entity_ref()
    field_ref = make_field_ref(entity_ref, label="Name")
    action = make_set_field_action(
        sequence_index=0,
        entity_ref=entity_ref,
        field_ref=field_ref,
        value="Acme",
    )
    _write_action(action, project)

    # Entity has only 1 observation in the DM → unsafe to rebind.
    dm = _dm_with(
        entities=[_stable_entity(entity_ref.entity_id, observation_count=1)],
        fields=[_stable_field(field_ref.field_id, entity_ref.entity_id, observation_count=1)],
    )

    engine = RebindEngine(project_dir=project, domain_model=dm)
    result = engine.run()

    assert result.manifest.actions_examined == 1
    assert result.manifest.actions_rebound == 0
    assert result.manifest.actions_skipped_unsafe == 1
    assert result.rebound_paths == []


def test_rebind_skips_action_when_entity_not_in_domain_model(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()

    entity_ref = make_entity_ref()
    field_ref = make_field_ref(entity_ref, label="Name")
    action = make_set_field_action(
        sequence_index=0,
        entity_ref=entity_ref,
        field_ref=field_ref,
        value="Acme",
    )
    _write_action(action, project)

    # DomainModel has no entities at all.
    dm = _dm_with(entities=[], fields=[])

    engine = RebindEngine(project_dir=project, domain_model=dm)
    result = engine.run()

    assert result.manifest.actions_examined == 1
    assert result.manifest.actions_rebound == 0
    assert result.manifest.actions_unchanged == 1


def test_rebind_emits_ambiguity_on_multiple_field_candidates(
    tmp_path: Path,
) -> None:
    """Two fields with the same canonical name on the same entity → emit
    a MULTIPLE_CANDIDATE_BINDINGS ambiguity instead of guessing."""
    project = tmp_path / "project"
    project.mkdir()

    entity_ref = make_entity_ref()
    field_ref = make_field_ref(entity_ref, label="Name")
    action = make_set_field_action(
        sequence_index=0,
        entity_ref=entity_ref,
        field_ref=field_ref,
        value="Acme",
    )
    _write_action(action, project)

    # Add a competing field with the SAME canonical_name but a different
    # field_id on the same entity.
    target_field = _stable_field(field_ref.field_id, entity_ref.entity_id)
    competing_field = DomainField(
        field_id="fl_" + "f" * 32,
        entity_id=entity_ref.entity_id,
        canonical_name="Name",  # same canonical name
        aliases=[],
        data_type=TypedValueKind.STRING,
        state=SchemaState.CANDIDATE,
        confidence=0.30,
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=4,
        provenance_refs=[],
        is_synthetic=True,
    )

    dm = _dm_with(
        entities=[_stable_entity(entity_ref.entity_id)],
        fields=[target_field, competing_field],
    )

    engine = RebindEngine(project_dir=project, domain_model=dm)
    result = engine.run()

    assert result.manifest.ambiguities_emitted >= 1
    assert result.manifest.actions_rebound == 0
    # Persisted ambiguity is loadable.
    assert len(result.ambiguity_paths) >= 1
    loaded = SchemaRegistry.load_path("AmbiguityItem", result.ambiguity_paths[0])
    assert loaded.kind == AmbiguityKind.MULTIPLE_CANDIDATE_BINDINGS


def test_rebound_action_round_trips_through_registry(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()

    entity_ref = make_entity_ref()
    field_ref = make_field_ref(entity_ref, label="Name")
    action = make_set_field_action(
        sequence_index=0,
        entity_ref=entity_ref,
        field_ref=field_ref,
        value="Acme",
    )
    _write_action(action, project)

    dm = _dm_with(
        entities=[_stable_entity(entity_ref.entity_id, observation_count=4)],
        fields=[_stable_field(field_ref.field_id, entity_ref.entity_id)],
    )
    engine = RebindEngine(project_dir=project, domain_model=dm)
    result = engine.run()

    assert result.rebound_paths
    loaded = SchemaRegistry.load_path(
        "SemanticAction", result.rebound_paths[0]
    )
    assert loaded.id.startswith("sa_")

    # Manifest also round-trips.
    loaded_m = SchemaRegistry.load_path(
        "RebindManifest", result.manifest_path
    )
    assert loaded_m.rebind_id == result.manifest.rebind_id
    assert len(loaded_m.rebound_pairs) == 1
