"""Anchor schema."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import Field

from workflow_intel.schemas._base import Confidence, StrictModel


class AnchorStrategy(str, Enum):
    A11Y_ROLE_NAME = "A11Y_ROLE_NAME"
    LABEL_PROXIMITY = "LABEL_PROXIMITY"
    STABLE_ATTRS = "STABLE_ATTRS"
    NEIGHBOR_FINGERPRINT = "NEIGHBOR_FINGERPRINT"
    VISUAL_REGION = "VISUAL_REGION"


class Anchor(StrictModel):
    strategy: AnchorStrategy
    payload: dict[str, Any]
    payload_hash: str = Field(min_length=8, max_length=128)
    observed_stability: Confidence
    first_seen: datetime
    last_seen: datetime
    observation_count: int = Field(ge=1)
