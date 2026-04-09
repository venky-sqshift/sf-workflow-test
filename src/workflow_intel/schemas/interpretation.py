"""InterpretationManifest — bookkeeping for one Interpreter run.

Not content-addressed. Identified by an opaque ULID `interpretation_id`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import ConfigDict, Field

from workflow_intel.schemas._base import ContentHash, SchemaVer, StrictModel, ULID

INTERPRETATION_SCHEMA_VERSION: SchemaVer = "0.6.0"


class InterpretationManifest(StrictModel):
    # Allow `model_*` field names without Pydantic's protected-namespace warning.
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_assignment=True,
        populate_by_name=True,
        protected_namespaces=(),
    )

    schema_version: SchemaVer = INTERPRETATION_SCHEMA_VERSION
    interpretation_id: ULID
    raw_trace_id: ContentHash
    recording_id: ULID

    semantic_action_ids: list[ContentHash] = Field(default_factory=list)

    started_at: datetime
    finished_at: datetime

    interpreter_version: SchemaVer
    llm_model_id: str = Field(min_length=1, max_length=200)
    prompt_version: str = Field(min_length=1, max_length=64)

    warnings: list[str] = Field(default_factory=list)
    counts_by_intent: dict[str, int] = Field(default_factory=dict)
    llm_call_ids: list[str] = Field(default_factory=list)
    raw_event_count: int = Field(ge=0)
    bundled_action_count: int = Field(ge=0)
    flagged_for_review_count: int = Field(ge=0)
    error_count: int = Field(ge=0, default=0)
    notes: Optional[str] = None
