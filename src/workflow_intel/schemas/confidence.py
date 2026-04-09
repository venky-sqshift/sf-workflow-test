"""ConfidenceBreakdown schema."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from workflow_intel.schemas._base import Confidence, StrictModel


class ConfidenceBreakdown(StrictModel):
    overall: Confidence
    intent: Confidence
    entity_binding: Confidence
    field_binding: Confidence
    value_binding: Confidence
    anchor_resolution: Confidence
    method: Literal["beta_update", "weighted_sources", "human_confirmed", "heuristic", "llm"]
    observations: int = Field(ge=1)
