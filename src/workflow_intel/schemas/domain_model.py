"""DomainModel schemas — Entity, Field, Relationship, DomainModelVersion.

Discovery v0 (Part A) populates these from the SemanticActions emitted by
the Interpreter. Subsequent slices will extend the model with adapter-
sourced metadata, layout context, and validation rules.

Entity, Field, and Relationship IDs are inherited from upstream sources
(interpreter-synthesized today, adapter-supplied tomorrow). Discovery does
NOT recompute them. Only `DomainModelVersion.id` is content-addressed at
this layer — its hash covers the full sorted contents of the version,
which makes the version reproducible across re-runs over the same inputs.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import Field, model_validator

from workflow_intel.common.errors import ContractViolation
from workflow_intel.common.hash_utils import compute_id
from workflow_intel.schemas._base import (
    Confidence,
    ContentHash,
    SchemaVer,
    StrictModel,
    ULID,
)
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind

DOMAIN_MODEL_SCHEMA_VERSION: SchemaVer = "0.7.0"


class SchemaState(str, Enum):
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    DEPRECATED = "DEPRECATED"


class EntityAlias(StrictModel):
    alias_name: str = Field(min_length=1, max_length=200)
    source_rank: SourceRank
    confidence: Confidence
    observation_count: int = Field(ge=1)


class FieldAlias(StrictModel):
    alias_name: str = Field(min_length=1, max_length=200)
    source_rank: SourceRank
    confidence: Confidence
    observation_count: int = Field(ge=1)


class Entity(StrictModel):
    schema_version: SchemaVer = DOMAIN_MODEL_SCHEMA_VERSION
    entity_id: ContentHash  # en_<hash>
    canonical_name: str = Field(min_length=1, max_length=200)
    aliases: list[EntityAlias] = Field(default_factory=list)
    state: SchemaState
    confidence: Confidence
    source_rank: SourceRank
    observation_count: int = Field(ge=1)
    provenance_refs: list[ContentHash] = Field(default_factory=list)
    adapter: Optional[str] = None
    url_pattern: Optional[str] = None
    is_synthetic: bool = True


class Field_(StrictModel):
    """Field schema. Class name suffixed with `_` to avoid collision with
    Pydantic's `Field` import in this module; the public alias `Field` is
    re-exported below.
    """

    schema_version: SchemaVer = DOMAIN_MODEL_SCHEMA_VERSION
    field_id: ContentHash  # fl_<hash>
    entity_id: ContentHash
    canonical_name: str = Field(min_length=1, max_length=200)
    aliases: list[FieldAlias] = Field(default_factory=list)
    data_type: TypedValueKind
    state: SchemaState
    confidence: Confidence
    source_rank: SourceRank
    observation_count: int = Field(ge=1)
    provenance_refs: list[ContentHash] = Field(default_factory=list)
    is_synthetic: bool = True


# Re-export under the natural name for callers.
DomainField = Field_


class Relationship(StrictModel):
    """Minimal relationship placeholder. Discovery v0 does not populate
    relationships; future slices will derive them from observed lookups
    and cross-record navigation.
    """

    schema_version: SchemaVer = DOMAIN_MODEL_SCHEMA_VERSION
    relationship_id: ContentHash  # rl_<hash>
    from_entity: ContentHash
    to_entity: ContentHash
    type: str = Field(min_length=1, max_length=64)
    confidence: Confidence


class DomainModelVersion(StrictModel):
    schema_version: SchemaVer = DOMAIN_MODEL_SCHEMA_VERSION
    id: ContentHash  # dm_<hash>
    parent_id: Optional[ContentHash] = None
    created_at: datetime
    created_by: str = Field(min_length=1, max_length=64)

    source_interpretation_ids: list[ULID] = Field(default_factory=list)
    source_semantic_action_ids: list[ContentHash] = Field(default_factory=list)

    entities: list[Entity] = Field(default_factory=list)
    fields: list[Field_] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)

    warnings: list[str] = Field(default_factory=list)
    fact_count: int = Field(ge=0)
    discovery_version: SchemaVer = DOMAIN_MODEL_SCHEMA_VERSION

    @model_validator(mode="after")
    def _check_id_matches_content(self) -> "DomainModelVersion":
        expected = compute_id("DomainModelVersion", self._id_payload())
        if self.id != expected:
            raise ContractViolation(
                f"DomainModelVersion.id mismatch: stored={self.id} expected={expected}"
            )
        return self

    def _id_payload(self) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        d.pop("id", None)
        return d


def build_domain_model_version(
    *,
    parent_id: Optional[str],
    created_at: datetime,
    created_by: str,
    source_interpretation_ids: list[str],
    source_semantic_action_ids: list[str],
    entities: list[Entity],
    fields: list[Field_],
    relationships: list[Relationship],
    warnings: list[str],
) -> DomainModelVersion:
    """Construct a DomainModelVersion with a content-addressed id.

    Entities and fields are sorted by id before hashing so the resulting
    DomainModelVersion id is stable across re-runs over the same inputs.
    """
    sorted_entities = sorted(entities, key=lambda e: e.entity_id)
    sorted_fields = sorted(fields, key=lambda f: f.field_id)
    sorted_rels = sorted(relationships, key=lambda r: r.relationship_id)
    sorted_interps = sorted(set(source_interpretation_ids))
    sorted_actions = sorted(set(source_semantic_action_ids))
    fact_count = len(sorted_entities) + len(sorted_fields) + len(sorted_rels)

    placeholder = "dm_" + "0" * 32
    temp = DomainModelVersion.model_construct(
        id=placeholder,
        parent_id=parent_id,
        created_at=created_at,
        created_by=created_by,
        source_interpretation_ids=sorted_interps,
        source_semantic_action_ids=sorted_actions,
        entities=sorted_entities,
        fields=sorted_fields,
        relationships=sorted_rels,
        warnings=warnings,
        fact_count=fact_count,
    )
    payload = temp.model_dump(mode="json")
    payload.pop("id", None)
    real_id = compute_id("DomainModelVersion", payload)
    return DomainModelVersion(
        id=real_id,
        parent_id=parent_id,
        created_at=created_at,
        created_by=created_by,
        source_interpretation_ids=sorted_interps,
        source_semantic_action_ids=sorted_actions,
        entities=sorted_entities,
        fields=sorted_fields,
        relationships=sorted_rels,
        warnings=warnings,
        fact_count=fact_count,
    )
