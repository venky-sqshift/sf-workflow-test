"""SemanticAction schema. See docs/architecture/v0.3-contracts.md §1."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import Field, model_validator

from workflow_intel.common.errors import ContractViolation
from workflow_intel.common.hash_utils import compute_id
from workflow_intel.schemas._base import ContentHash, SchemaVer, StrictModel, ULID
from workflow_intel.schemas.anchors import Anchor
from workflow_intel.schemas.confidence import ConfidenceBreakdown
from workflow_intel.schemas.primitives import TypedValue
from workflow_intel.schemas.refs import EntityRef, EvidenceRef, FieldRef

SEMANTIC_ACTION_SCHEMA_VERSION: SchemaVer = "0.3.0"


class Intent(str, Enum):
    NAVIGATE = "NAVIGATE"
    OPEN_RECORD = "OPEN_RECORD"
    SET_FIELD = "SET_FIELD"
    PICK_OPTION = "PICK_OPTION"
    TOGGLE = "TOGGLE"
    SEARCH = "SEARCH"
    CLICK_ACTION = "CLICK_ACTION"
    SUBMIT = "SUBMIT"
    CONFIRM = "CONFIRM"
    DISMISS = "DISMISS"
    OPEN_RELATED = "OPEN_RELATED"


# Required-by-intent matrix. Validator-enforced. See contracts §1.
_REQUIRED_BY_INTENT: dict[Intent, set[str]] = {
    Intent.NAVIGATE: {"target_url"},
    Intent.OPEN_RECORD: {"entity_ref"},
    Intent.SET_FIELD: {"entity_ref", "field_ref", "value"},
    Intent.PICK_OPTION: {"entity_ref", "field_ref", "value"},
    Intent.TOGGLE: {"entity_ref", "field_ref", "value"},
    Intent.SEARCH: {"entity_ref", "value"},
    Intent.CLICK_ACTION: {"entity_ref", "action_label"},
    Intent.SUBMIT: {"entity_ref", "action_label"},
    Intent.CONFIRM: {"action_label"},
    Intent.DISMISS: {"action_label"},
    Intent.OPEN_RELATED: {"entity_ref"},
}


class SemanticAction(StrictModel):
    schema_version: SchemaVer = SEMANTIC_ACTION_SCHEMA_VERSION
    id: ContentHash
    sequence_index: int = Field(ge=0)
    recording_id: ULID
    timestamp: datetime

    intent: Intent
    confidence: ConfidenceBreakdown

    entity_ref: Optional[EntityRef] = None
    field_ref: Optional[FieldRef] = None
    value: Optional[TypedValue] = None
    action_label: Optional[str] = None
    target_url: Optional[str] = None

    anchors: list[Anchor] = Field(min_length=1)
    evidence: list[EvidenceRef] = Field(min_length=1)
    raw_event_ids: list[ContentHash] = Field(min_length=1)

    snapshot_before_id: Optional[ContentHash] = None
    snapshot_after_id: Optional[ContentHash] = None

    interpreter_version: SchemaVer
    llm_call_ids: list[str] = Field(default_factory=list)
    flagged_for_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_required_by_intent(self) -> "SemanticAction":
        required = _REQUIRED_BY_INTENT[self.intent]
        missing = [name for name in required if getattr(self, name) is None]
        if missing:
            raise ContractViolation(
                f"SemanticAction[{self.intent.value}] missing required fields: {missing}"
            )
        return self

    @model_validator(mode="after")
    def _check_id_matches_content(self) -> "SemanticAction":
        expected = compute_id("SemanticAction", self._id_payload())
        if self.id != expected:
            raise ContractViolation(
                f"SemanticAction.id mismatch: stored={self.id} expected={expected}"
            )
        return self

    def _id_payload(self) -> dict[str, Any]:
        return self.model_dump(
            mode="json",
            exclude={"id", "flagged_for_review", "review_reasons"},
        )


def build_semantic_action(**kwargs: Any) -> SemanticAction:
    """Construct a SemanticAction with a content-addressed id.

    Uses Pydantic's `model_construct` to materialize a temporary instance
    so the canonical id payload can be serialized without tripping the
    `_check_id_matches_content` validator on the placeholder.
    """
    if "id" in kwargs:
        raise ContractViolation(
            "Do not pass `id` to build_semantic_action; it is computed."
        )

    kwargs.setdefault("flagged_for_review", False)
    kwargs.setdefault("review_reasons", [])
    kwargs.setdefault("llm_call_ids", [])

    placeholder = "sa_" + "0" * 32
    temp = SemanticAction.model_construct(id=placeholder, **kwargs)
    payload = temp.model_dump(
        mode="json",
        exclude={"id", "flagged_for_review", "review_reasons"},
    )
    real_id = compute_id("SemanticAction", payload)
    return SemanticAction(id=real_id, **kwargs)
