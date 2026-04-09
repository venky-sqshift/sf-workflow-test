"""Deterministic confidence scoring for discovered facts.

Inputs:
  - source_rank        — S1 > S2 > S3 > S4
  - observation_count  — how many times a fact has been seen
  - is_synthetic       — facts that are interpreter-synthesized (URL-derived
                          entity_refs etc.) are capped lower than real facts

Output: confidence ∈ [0, 1].

The model is intentionally simple and frozen here so it can be reasoned
about in tests. Source-precedence reconciliation lives in
`reconciliation.py`; this module knows nothing about merging.
"""

from __future__ import annotations

from workflow_intel.schemas.domain_model import SchemaState
from workflow_intel.schemas.primitives import SourceRank

# Starting confidence per source rank.
_SOURCE_BASE: dict[SourceRank, float] = {
    SourceRank.S1_PLATFORM_METADATA: 0.95,
    SourceRank.S2_NETWORK: 0.80,
    SourceRank.S3_UI_OBSERVATION: 0.65,
    SourceRank.S4_LLM_INFERENCE: 0.30,
}

# Per-observation bump (additive). Saturates at the per-source cap.
_OBSERVATION_BUMP: dict[SourceRank, float] = {
    SourceRank.S1_PLATFORM_METADATA: 0.00,  # already saturated
    SourceRank.S2_NETWORK: 0.04,
    SourceRank.S3_UI_OBSERVATION: 0.06,
    SourceRank.S4_LLM_INFERENCE: 0.05,
}

# Per-source ceiling.
_SOURCE_CAP: dict[SourceRank, float] = {
    SourceRank.S1_PLATFORM_METADATA: 0.99,
    SourceRank.S2_NETWORK: 0.97,
    SourceRank.S3_UI_OBSERVATION: 0.92,
    SourceRank.S4_LLM_INFERENCE: 0.55,
}

# Hard cap applied when the underlying fact is interpreter-synthesized.
# A synthetic fact never crosses this line, no matter how many times it
# is observed; only a higher-rank source can lift it.
SYNTHETIC_HARD_CAP: float = 0.60

# Source-rank ordering. Higher value = higher precedence.
_RANK_ORDER: dict[SourceRank, int] = {
    SourceRank.S4_LLM_INFERENCE: 1,
    SourceRank.S3_UI_OBSERVATION: 2,
    SourceRank.S2_NETWORK: 3,
    SourceRank.S1_PLATFORM_METADATA: 4,
}

# Promotion to CONFIRMED requires both observation count AND confidence.
CONFIRM_MIN_OBSERVATIONS: int = 3
CONFIRM_MIN_CONFIDENCE: float = 0.70


def rank_value(rank: SourceRank) -> int:
    """Return the integer ordering for a source rank."""
    return _RANK_ORDER[rank]


def higher_rank(a: SourceRank, b: SourceRank) -> SourceRank:
    """Return whichever rank wins under source precedence."""
    return a if rank_value(a) >= rank_value(b) else b


def score_confidence(
    *,
    source_rank: SourceRank,
    observation_count: int,
    is_synthetic: bool,
) -> float:
    """Compute the confidence for a fact at this source rank.

    Deterministic. Same inputs → same output.
    """
    if observation_count < 1:
        observation_count = 1

    base = _SOURCE_BASE[source_rank]
    bump = _OBSERVATION_BUMP[source_rank]
    raw = base + bump * (observation_count - 1)

    cap = _SOURCE_CAP[source_rank]
    if is_synthetic:
        cap = min(cap, SYNTHETIC_HARD_CAP)

    return max(0.0, min(raw, cap))


def state_for(*, confidence: float, observation_count: int) -> SchemaState:
    """Promote a fact to CONFIRMED iff it crosses both thresholds."""
    if (
        observation_count >= CONFIRM_MIN_OBSERVATIONS
        and confidence >= CONFIRM_MIN_CONFIDENCE
    ):
        return SchemaState.CONFIRMED
    return SchemaState.CANDIDATE
