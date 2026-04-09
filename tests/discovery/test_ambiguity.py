"""Ambiguity detection rules + persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from workflow_intel.discovery.ambiguity_inbox import detect_ambiguities
from workflow_intel.discovery.ambiguity_store import AmbiguityStore
from workflow_intel.discovery.confidence_engine import score_confidence
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.ambiguity import (
    AmbiguityKind,
    AmbiguityStatus,
)
from workflow_intel.schemas.domain_model import (
    DomainField,
    Entity,
    EntityAlias,
    SchemaState,
    build_domain_model_version,
)
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind

TS = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)


def _entity(
    *,
    entity_id: str = "en_" + "a" * 32,
    name: str = "example.com/app",
    observation_count: int = 1,
    aliases=None,
) -> Entity:
    conf = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=observation_count,
        is_synthetic=True,
    )
    return Entity(
        entity_id=entity_id,
        canonical_name=name,
        aliases=aliases or [],
        state=SchemaState.CANDIDATE,
        confidence=conf,
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=observation_count,
        provenance_refs=["sa_" + "1" * 32],
        adapter="generic_web",
        url_pattern="https://example.com/app",
        is_synthetic=True,
    )


def _dm_with(entities: list[Entity], fields: list[DomainField] = None):  # type: ignore[assignment]
    return build_domain_model_version(
        parent_id=None,
        created_at=TS,
        created_by="discovery_v0:test",
        source_interpretation_ids=["01HXYZ0123456789ABCDEFGHJK"],
        source_semantic_action_ids=["sa_" + "1" * 32],
        entities=entities,
        fields=fields or [],
        relationships=[],
        warnings=[],
    )


def test_low_confidence_synthetic_entity_emits_ambiguity() -> None:
    """A stable (>=3 observations) synthetic entity is below 0.70 → emit."""
    e = _entity(observation_count=4)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    assert any(i.kind == AmbiguityKind.LOW_CONFIDENCE_ENTITY for i in items)
    item = next(i for i in items if i.kind == AmbiguityKind.LOW_CONFIDENCE_ENTITY)
    assert item.status == AmbiguityStatus.OPEN
    assert e.entity_id in item.related_entity_ids
    assert item.related_domain_model_id == dm.id


def test_single_observation_entity_does_not_emit_low_confidence() -> None:
    """An entity seen only once is too unstable to flag."""
    e = _entity(observation_count=1)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    assert not any(
        i.kind == AmbiguityKind.LOW_CONFIDENCE_ENTITY for i in items
    )


def test_entity_name_conflict_emits_ambiguity() -> None:
    """Two roughly-balanced labels on the same entity → conflict."""
    aliases = [
        EntityAlias(
            alias_name="Acme Account",
            source_rank=SourceRank.S4_LLM_INFERENCE,
            confidence=0.30,
            observation_count=2,
        )
    ]
    # canonical_count = 4 - 2 = 2; alias_count = 2; ratio = 1.0 → conflict
    e = _entity(observation_count=4, aliases=aliases)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    assert any(i.kind == AmbiguityKind.ENTITY_NAME_CONFLICT for i in items)


def test_dominant_canonical_name_does_not_conflict() -> None:
    """A canonical name with 10x more observations than its top alias is fine."""
    aliases = [
        EntityAlias(
            alias_name="rare-label",
            source_rank=SourceRank.S4_LLM_INFERENCE,
            confidence=0.30,
            observation_count=1,
        )
    ]
    # canonical_count = 11 - 1 = 10; alias = 1; ratio = 0.1 → no conflict
    e = _entity(observation_count=11, aliases=aliases)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    assert not any(
        i.kind == AmbiguityKind.ENTITY_NAME_CONFLICT for i in items
    )


def test_inbox_persistence_round_trips(tmp_path: Path) -> None:
    e = _entity(observation_count=4)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    assert items

    store = AmbiguityStore(tmp_path)
    paths = store.put_many(items)
    assert all(p.exists() for p in paths)
    assert len(store) == len(items)

    loaded = store.list_all()
    assert {i.ambiguity_id for i in loaded} == {i.ambiguity_id for i in items}


def test_inbox_filters_by_status_and_kind(tmp_path: Path) -> None:
    e = _entity(observation_count=4)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    store = AmbiguityStore(tmp_path)
    store.put_many(items)

    open_items = store.list_all(status_filter=AmbiguityStatus.OPEN)
    assert len(open_items) == len(items)

    resolved = store.list_all(status_filter=AmbiguityStatus.RESOLVED)
    assert resolved == []

    low_conf = store.list_all(kind_filter=AmbiguityKind.LOW_CONFIDENCE_ENTITY)
    assert low_conf == [i for i in items if i.kind == AmbiguityKind.LOW_CONFIDENCE_ENTITY]


def test_ambiguity_round_trips_through_registry(tmp_path: Path) -> None:
    e = _entity(observation_count=4)
    dm = _dm_with([e])
    items = detect_ambiguities(domain_model=dm)
    store = AmbiguityStore(tmp_path)
    paths = store.put_many(items)

    for path in paths:
        loaded = SchemaRegistry.load_path("AmbiguityItem", path)
        assert loaded.schema_version == "0.7.0"
        assert loaded.status == AmbiguityStatus.OPEN
