"""DomainModelVersion: id determinism + registry round-trip."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from workflow_intel.common.errors import ContractViolation
from workflow_intel.discovery.confidence_engine import score_confidence
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.domain_model import (
    DOMAIN_MODEL_SCHEMA_VERSION,
    DomainField,
    DomainModelVersion,
    Entity,
    SchemaState,
    build_domain_model_version,
)
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind

TS = datetime(2026, 4, 8, 12, 0, 0, tzinfo=timezone.utc)


def _entity():
    conf = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=2,
        is_synthetic=True,
    )
    return Entity(
        entity_id="en_" + "a" * 32,
        canonical_name="example.com/app",
        aliases=[],
        state=SchemaState.CANDIDATE,
        confidence=conf,
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=2,
        provenance_refs=["sa_" + "1" * 32],
        adapter="generic_web",
        url_pattern="https://example.com/app",
        is_synthetic=True,
    )


def _field():
    conf = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=1,
        is_synthetic=True,
    )
    return DomainField(
        field_id="fl_" + "b" * 32,
        entity_id="en_" + "a" * 32,
        canonical_name="Name",
        aliases=[],
        data_type=TypedValueKind.STRING,
        state=SchemaState.CANDIDATE,
        confidence=conf,
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=1,
        provenance_refs=["sa_" + "1" * 32],
        is_synthetic=True,
    )


def _kwargs():
    return dict(
        parent_id=None,
        created_at=TS,
        created_by="discovery_v0:test",
        source_interpretation_ids=["01HXYZ0123456789ABCDEFGHJK"],
        source_semantic_action_ids=["sa_" + "1" * 32],
        entities=[_entity()],
        fields=[_field()],
        relationships=[],
        warnings=[],
    )


def test_build_domain_model_version_id_is_deterministic() -> None:
    a = build_domain_model_version(**_kwargs())
    b = build_domain_model_version(**_kwargs())
    assert a.id == b.id
    assert a.id.startswith("dm_")


def test_passing_id_directly_is_rejected() -> None:
    """The validator catches mismatched ids on direct construction."""
    with pytest.raises(ContractViolation):
        DomainModelVersion(
            schema_version=DOMAIN_MODEL_SCHEMA_VERSION,
            id="dm_" + "0" * 32,
            parent_id=None,
            created_at=TS,
            created_by="test",
            source_interpretation_ids=[],
            source_semantic_action_ids=[],
            entities=[],
            fields=[],
            relationships=[],
            warnings=[],
            fact_count=0,
        )


def test_round_trips_through_registry() -> None:
    dm = build_domain_model_version(**_kwargs())
    dumped = SchemaRegistry.dump(dm)
    loaded = SchemaRegistry.load("DomainModelVersion", dumped)
    assert loaded.id == dm.id
    assert len(loaded.entities) == 1
    assert len(loaded.fields) == 1


def test_fact_count_reflects_contents() -> None:
    dm = build_domain_model_version(**_kwargs())
    assert dm.fact_count == 2  # 1 entity + 1 field + 0 relationships
