"""RebindManifest — bookkeeping for one Rebind run.

Identified by an opaque ULID. Not content-addressed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import Field

from workflow_intel.schemas._base import ContentHash, SchemaVer, StrictModel, ULID

REBIND_MANIFEST_SCHEMA_VERSION: SchemaVer = "0.7.0"


class RebindPair(StrictModel):
    """One original→rebound mapping."""

    original_id: ContentHash
    rebound_id: ContentHash


class RebindManifest(StrictModel):
    schema_version: SchemaVer = REBIND_MANIFEST_SCHEMA_VERSION
    rebind_id: ULID
    source_domain_model_id: ContentHash

    started_at: datetime
    finished_at: datetime

    actions_examined: int = Field(ge=0)
    actions_rebound: int = Field(ge=0)
    actions_unchanged: int = Field(ge=0)
    actions_skipped_unsafe: int = Field(ge=0)
    ambiguities_emitted: int = Field(ge=0)

    rebound_pairs: list[RebindPair] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    notes: Optional[str] = None
