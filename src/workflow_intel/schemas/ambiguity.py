"""Ambiguity inbox schemas.

AmbiguityItem is mutable in the conceptual sense — its `status` and
`resolved_at` change over time — but at the schema level it is still
frozen. Mutations are performed by writing a NEW AmbiguityItem with the
same `ambiguity_id`. The store overwrites the on-disk file in place.

Identifiers are opaque ULIDs, NOT content-addressed: a resolved item must
keep its identity through state transitions.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import Field

from workflow_intel.schemas._base import ContentHash, SchemaVer, StrictModel, ULID

AMBIGUITY_SCHEMA_VERSION: SchemaVer = "0.7.0"


class AmbiguityKind(str, Enum):
    ENTITY_NAME_CONFLICT = "ENTITY_NAME_CONFLICT"
    FIELD_NAME_CONFLICT = "FIELD_NAME_CONFLICT"
    LOW_CONFIDENCE_ENTITY = "LOW_CONFIDENCE_ENTITY"
    LOW_CONFIDENCE_FIELD = "LOW_CONFIDENCE_FIELD"
    MULTIPLE_CANDIDATE_BINDINGS = "MULTIPLE_CANDIDATE_BINDINGS"


class AmbiguityStatus(str, Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    IGNORED = "IGNORED"


class AmbiguitySeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AmbiguityItem(StrictModel):
    schema_version: SchemaVer = AMBIGUITY_SCHEMA_VERSION
    ambiguity_id: ULID
    kind: AmbiguityKind
    status: AmbiguityStatus = AmbiguityStatus.OPEN
    severity: AmbiguitySeverity

    related_domain_model_id: Optional[ContentHash] = None
    related_semantic_action_ids: list[ContentHash] = Field(default_factory=list)
    related_entity_ids: list[ContentHash] = Field(default_factory=list)
    related_field_ids: list[ContentHash] = Field(default_factory=list)

    summary: str = Field(min_length=1, max_length=512)
    details: dict[str, Any] = Field(default_factory=dict)

    created_at: datetime
    resolved_at: Optional[datetime] = None
    resolution_note: Optional[str] = None
