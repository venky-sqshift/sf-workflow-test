"""RawTrace schema — the immutable source of truth produced by the Recorder.

Every higher-level artifact (SemanticAction, BusinessStateSnapshot,
WorkflowGraph, TestCase) is recomputable from one or more RawTraces.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import Field, model_validator

from workflow_intel.common.errors import ContractViolation
from workflow_intel.common.hash_utils import compute_id
from workflow_intel.schemas._base import ContentHash, SchemaVer, StrictModel, ULID
from workflow_intel.schemas.refs import EvidenceRef

RAW_TRACE_SCHEMA_VERSION: SchemaVer = "0.5.0"


class RawEventKind(str, Enum):
    CLICK = "CLICK"
    INPUT = "INPUT"
    CHANGE = "CHANGE"
    SUBMIT = "SUBMIT"
    KEYDOWN = "KEYDOWN"
    NAVIGATION = "NAVIGATION"
    NETWORK_REQUEST = "NETWORK_REQUEST"
    NETWORK_RESPONSE = "NETWORK_RESPONSE"


class BoundingBox(StrictModel):
    x: float
    y: float
    w: float
    h: float


class ElementInfo(StrictModel):
    """Lightweight description of a target DOM element.

    Intentionally NOT a full DOM snapshot — that lives in the evidence
    store. These are the fields the interpreter needs to extract anchors.
    """

    tag: Optional[str] = None
    id: Optional[str] = None
    name: Optional[str] = None
    type: Optional[str] = None
    role: Optional[str] = None
    aria_label: Optional[str] = None
    text: Optional[str] = Field(default=None, max_length=512)
    value: Optional[str] = Field(default=None, max_length=2048)
    attributes: dict[str, str] = Field(default_factory=dict)
    bounding_box: Optional[BoundingBox] = None


class NetworkInfo(StrictModel):
    request_id: Optional[str] = None
    method: str
    url: str
    status: Optional[int] = None
    resource_type: Optional[str] = None
    request_body_ref: Optional[ContentHash] = None
    response_body_ref: Optional[ContentHash] = None


class FrameContext(StrictModel):
    frame_url: Optional[str] = None
    is_main_frame: bool = True


class RawEvent(StrictModel):
    sequence: int = Field(ge=0)
    kind: RawEventKind
    timestamp: datetime
    url: Optional[str] = None
    frame: FrameContext = Field(default_factory=FrameContext)
    target: Optional[ElementInfo] = None
    network: Optional[NetworkInfo] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class RawTrace(StrictModel):
    schema_version: SchemaVer = RAW_TRACE_SCHEMA_VERSION
    id: ContentHash
    recording_id: ULID
    name: str = Field(min_length=1, max_length=200)
    adapter_name: str = Field(min_length=1, max_length=64)
    start_url: str
    started_at: datetime
    ended_at: datetime
    events: list[RawEvent] = Field(default_factory=list)
    evidence_manifest: list[ContentHash] = Field(default_factory=list)
    recorder_version: SchemaVer = RAW_TRACE_SCHEMA_VERSION

    @model_validator(mode="after")
    def _check_id_matches_content(self) -> "RawTrace":
        expected = compute_id("RawTrace", self._id_payload())
        if self.id != expected:
            raise ContractViolation(
                f"RawTrace.id mismatch: stored={self.id} expected={expected}"
            )
        return self

    def _id_payload(self) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        d.pop("id", None)
        return d


def build_raw_trace(
    *,
    recording_id: str,
    name: str,
    adapter_name: str,
    start_url: str,
    started_at: datetime,
    ended_at: datetime,
    events: list[RawEvent],
    evidence_manifest: list[str],
) -> RawTrace:
    """Construct a RawTrace, computing its content-addressed id.

    This is the only sanctioned construction path outside the schema registry.
    """
    placeholder = "rt_" + "0" * 32
    temp = RawTrace.model_construct(
        id=placeholder,
        recording_id=recording_id,
        name=name,
        adapter_name=adapter_name,
        start_url=start_url,
        started_at=started_at,
        ended_at=ended_at,
        events=events,
        evidence_manifest=evidence_manifest,
    )
    payload = temp.model_dump(mode="json")
    payload.pop("id", None)
    real_id = compute_id("RawTrace", payload)
    return RawTrace(
        id=real_id,
        recording_id=recording_id,
        name=name,
        adapter_name=adapter_name,
        start_url=start_url,
        started_at=started_at,
        ended_at=ended_at,
        events=events,
        evidence_manifest=evidence_manifest,
    )
