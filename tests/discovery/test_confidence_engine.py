"""Confidence engine: monotonic growth + per-source caps + state promotion."""

from __future__ import annotations

from workflow_intel.discovery.confidence_engine import (
    CONFIRM_MIN_CONFIDENCE,
    CONFIRM_MIN_OBSERVATIONS,
    SYNTHETIC_HARD_CAP,
    higher_rank,
    rank_value,
    score_confidence,
    state_for,
)
from workflow_intel.schemas.domain_model import SchemaState
from workflow_intel.schemas.primitives import SourceRank


def test_confidence_increases_with_observations() -> None:
    seq = [
        score_confidence(
            source_rank=SourceRank.S3_UI_OBSERVATION,
            observation_count=n,
            is_synthetic=False,
        )
        for n in range(1, 6)
    ]
    assert seq == sorted(seq), f"not monotonic: {seq}"
    assert seq[0] < seq[-1]


def test_synthetic_facts_capped_at_hard_limit() -> None:
    high = score_confidence(
        source_rank=SourceRank.S3_UI_OBSERVATION,
        observation_count=100,
        is_synthetic=True,
    )
    assert high <= SYNTHETIC_HARD_CAP + 1e-9


def test_higher_source_rank_yields_higher_base() -> None:
    s1 = score_confidence(
        source_rank=SourceRank.S1_PLATFORM_METADATA,
        observation_count=1,
        is_synthetic=False,
    )
    s2 = score_confidence(
        source_rank=SourceRank.S2_NETWORK,
        observation_count=1,
        is_synthetic=False,
    )
    s3 = score_confidence(
        source_rank=SourceRank.S3_UI_OBSERVATION,
        observation_count=1,
        is_synthetic=False,
    )
    s4 = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=1,
        is_synthetic=False,
    )
    assert s1 > s2 > s3 > s4


def test_state_promotion_thresholds() -> None:
    # Below either threshold → CANDIDATE.
    assert state_for(confidence=0.99, observation_count=1) == SchemaState.CANDIDATE
    assert (
        state_for(confidence=0.50, observation_count=10) == SchemaState.CANDIDATE
    )
    # Both crossed → CONFIRMED.
    assert (
        state_for(
            confidence=CONFIRM_MIN_CONFIDENCE,
            observation_count=CONFIRM_MIN_OBSERVATIONS,
        )
        == SchemaState.CONFIRMED
    )


def test_synthetic_s4_never_confirms() -> None:
    """Synthetic S4 facts can never reach CONFIRMED state in v0."""
    conf = score_confidence(
        source_rank=SourceRank.S4_LLM_INFERENCE,
        observation_count=100,
        is_synthetic=True,
    )
    assert conf < CONFIRM_MIN_CONFIDENCE
    assert state_for(confidence=conf, observation_count=100) == SchemaState.CANDIDATE


def test_rank_value_orders_correctly() -> None:
    assert (
        rank_value(SourceRank.S1_PLATFORM_METADATA)
        > rank_value(SourceRank.S2_NETWORK)
        > rank_value(SourceRank.S3_UI_OBSERVATION)
        > rank_value(SourceRank.S4_LLM_INFERENCE)
    )


def test_higher_rank_picks_winner() -> None:
    assert (
        higher_rank(SourceRank.S4_LLM_INFERENCE, SourceRank.S2_NETWORK)
        == SourceRank.S2_NETWORK
    )
    assert (
        higher_rank(SourceRank.S1_PLATFORM_METADATA, SourceRank.S3_UI_OBSERVATION)
        == SourceRank.S1_PLATFORM_METADATA
    )
