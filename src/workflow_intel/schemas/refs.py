"""Cross-schema reference primitives. Kept dependency-light."""

from __future__ import annotations

from typing import Optional

from pydantic import Field

from workflow_intel.schemas._base import Confidence, ContentHash, StrictModel
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind


class EvidenceRef(StrictModel):
    """Pointer to an immutable blob in the EvidenceStore."""

    blob_id: ContentHash
    kind: str = Field(min_length=1, max_length=64)
    byte_range: Optional[tuple[int, int]] = None
    selector_path: Optional[str] = None


class EntityRef(StrictModel):
    canonical_name: str = Field(min_length=1, max_length=200)
    entity_id: ContentHash
    record_id: Optional[str] = None
    adapter: Optional[str] = None
    confidence: Confidence
    source_rank: SourceRank


class FieldRef(StrictModel):
    entity_id: ContentHash
    canonical_name: str = Field(min_length=1, max_length=200)
    field_id: ContentHash
    data_type: TypedValueKind
    confidence: Confidence
    source_rank: SourceRank
