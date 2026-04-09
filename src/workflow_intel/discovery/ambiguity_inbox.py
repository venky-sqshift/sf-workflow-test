"""Deterministic ambiguity detection over a built DomainModelVersion.

Rules (v0.7b):

  LOW_CONFIDENCE_ENTITY
    An entity has been observed at least
    `LOW_CONFIDENCE_OBS_THRESHOLD` times but its confidence is still
    below `LOW_CONFIDENCE_THRESHOLD`. This is the typical synthetic-S4
    case: stable observations, but no higher-rank source ever lifted
    the cap.

  ENTITY_NAME_CONFLICT
    An entity has at least one alias whose observation count is at
    least `NAME_CONFLICT_RATIO` of the canonical's count. The
    canonical's count is `entity.observation_count - sum(alias counts)`.

  LOW_CONFIDENCE_FIELD
    Field analogue of LOW_CONFIDENCE_ENTITY.

  FIELD_NAME_CONFLICT
    Field analogue of ENTITY_NAME_CONFLICT.

  MULTIPLE_CANDIDATE_BINDINGS
    Emitted by the rebind engine, NOT here. Lives in `rebind.py`.

Severity is assigned conservatively:
  - LOW   : low-confidence single-name facts
  - MED   : name conflicts (data integrity is in question)
  - HIGH  : reserved for rebind-time conflicts and future adapter drift
"""

from __future__ import annotations

from typing import Any

from workflow_intel.common.clock import now_utc
from workflow_intel.common.ids import new_run_id
from workflow_intel.discovery.confidence_engine import (
    CONFIRM_MIN_CONFIDENCE,
)
from workflow_intel.schemas.ambiguity import (
    AmbiguityItem,
    AmbiguityKind,
    AmbiguitySeverity,
    AmbiguityStatus,
)
from workflow_intel.schemas.domain_model import (
    DomainField,
    DomainModelVersion,
    Entity,
)

LOW_CONFIDENCE_OBS_THRESHOLD: int = 3
LOW_CONFIDENCE_THRESHOLD: float = CONFIRM_MIN_CONFIDENCE  # 0.70
NAME_CONFLICT_RATIO: float = 0.50


def detect_ambiguities(
    *, domain_model: DomainModelVersion
) -> list[AmbiguityItem]:
    """Return all ambiguities discovered in the given DomainModelVersion."""
    items: list[AmbiguityItem] = []

    for entity in domain_model.entities:
        items.extend(_check_entity(entity, domain_model.id))

    for field in domain_model.fields:
        items.extend(_check_field(field, domain_model.id))

    return items


# ---------------------------------------------------------------------------
# Per-entity rules
# ---------------------------------------------------------------------------


def _check_entity(entity: Entity, dm_id: str) -> list[AmbiguityItem]:
    out: list[AmbiguityItem] = []

    # Rule 1: low-confidence stable entity.
    if (
        entity.observation_count >= LOW_CONFIDENCE_OBS_THRESHOLD
        and entity.confidence < LOW_CONFIDENCE_THRESHOLD
    ):
        out.append(
            _make(
                kind=AmbiguityKind.LOW_CONFIDENCE_ENTITY,
                severity=AmbiguitySeverity.LOW,
                related_domain_model_id=dm_id,
                related_entity_ids=[entity.entity_id],
                related_semantic_action_ids=list(entity.provenance_refs),
                summary=(
                    f"Entity {entity.canonical_name!r} has "
                    f"{entity.observation_count} observations but confidence "
                    f"is only {entity.confidence:.2f} (synthetic source); "
                    f"needs higher-rank evidence to confirm."
                ),
                details={
                    "entity_id": entity.entity_id,
                    "canonical_name": entity.canonical_name,
                    "observation_count": entity.observation_count,
                    "confidence": entity.confidence,
                    "source_rank": entity.source_rank.value,
                    "is_synthetic": entity.is_synthetic,
                },
            )
        )

    # Rule 2: entity name conflict.
    if entity.aliases:
        canonical_count = entity.observation_count - sum(
            a.observation_count for a in entity.aliases
        )
        top_alias = entity.aliases[0]
        if (
            canonical_count > 0
            and top_alias.observation_count
            >= max(1, int(canonical_count * NAME_CONFLICT_RATIO))
        ):
            out.append(
                _make(
                    kind=AmbiguityKind.ENTITY_NAME_CONFLICT,
                    severity=AmbiguitySeverity.MEDIUM,
                    related_domain_model_id=dm_id,
                    related_entity_ids=[entity.entity_id],
                    related_semantic_action_ids=list(entity.provenance_refs),
                    summary=(
                        f"Entity {entity.entity_id} has competing labels: "
                        f"{entity.canonical_name!r} ({canonical_count}) vs "
                        f"{top_alias.alias_name!r} ({top_alias.observation_count})."
                    ),
                    details={
                        "entity_id": entity.entity_id,
                        "canonical_name": entity.canonical_name,
                        "canonical_count": canonical_count,
                        "competing": [
                            {
                                "name": a.alias_name,
                                "count": a.observation_count,
                                "source_rank": a.source_rank.value,
                            }
                            for a in entity.aliases
                        ],
                    },
                )
            )

    return out


# ---------------------------------------------------------------------------
# Per-field rules
# ---------------------------------------------------------------------------


def _check_field(field: DomainField, dm_id: str) -> list[AmbiguityItem]:
    out: list[AmbiguityItem] = []

    if (
        field.observation_count >= LOW_CONFIDENCE_OBS_THRESHOLD
        and field.confidence < LOW_CONFIDENCE_THRESHOLD
    ):
        out.append(
            _make(
                kind=AmbiguityKind.LOW_CONFIDENCE_FIELD,
                severity=AmbiguitySeverity.LOW,
                related_domain_model_id=dm_id,
                related_entity_ids=[field.entity_id],
                related_field_ids=[field.field_id],
                related_semantic_action_ids=list(field.provenance_refs),
                summary=(
                    f"Field {field.canonical_name!r} on entity "
                    f"{field.entity_id} has {field.observation_count} "
                    f"observations but confidence is {field.confidence:.2f}."
                ),
                details={
                    "field_id": field.field_id,
                    "entity_id": field.entity_id,
                    "canonical_name": field.canonical_name,
                    "observation_count": field.observation_count,
                    "confidence": field.confidence,
                    "source_rank": field.source_rank.value,
                    "is_synthetic": field.is_synthetic,
                },
            )
        )

    if field.aliases:
        canonical_count = field.observation_count - sum(
            a.observation_count for a in field.aliases
        )
        top_alias = field.aliases[0]
        if (
            canonical_count > 0
            and top_alias.observation_count
            >= max(1, int(canonical_count * NAME_CONFLICT_RATIO))
        ):
            out.append(
                _make(
                    kind=AmbiguityKind.FIELD_NAME_CONFLICT,
                    severity=AmbiguitySeverity.MEDIUM,
                    related_domain_model_id=dm_id,
                    related_entity_ids=[field.entity_id],
                    related_field_ids=[field.field_id],
                    related_semantic_action_ids=list(field.provenance_refs),
                    summary=(
                        f"Field {field.field_id} on entity {field.entity_id} "
                        f"has competing labels: {field.canonical_name!r} "
                        f"({canonical_count}) vs {top_alias.alias_name!r} "
                        f"({top_alias.observation_count})."
                    ),
                    details={
                        "field_id": field.field_id,
                        "entity_id": field.entity_id,
                        "canonical_name": field.canonical_name,
                        "canonical_count": canonical_count,
                        "competing": [
                            {
                                "name": a.alias_name,
                                "count": a.observation_count,
                                "source_rank": a.source_rank.value,
                            }
                            for a in field.aliases
                        ],
                    },
                )
            )

    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make(
    *,
    kind: AmbiguityKind,
    severity: AmbiguitySeverity,
    related_domain_model_id: str,
    summary: str,
    details: dict[str, Any],
    related_semantic_action_ids: list[str] = None,  # type: ignore[assignment]
    related_entity_ids: list[str] = None,  # type: ignore[assignment]
    related_field_ids: list[str] = None,  # type: ignore[assignment]
) -> AmbiguityItem:
    return AmbiguityItem(
        ambiguity_id=new_run_id(),
        kind=kind,
        status=AmbiguityStatus.OPEN,
        severity=severity,
        related_domain_model_id=related_domain_model_id,
        related_semantic_action_ids=list(related_semantic_action_ids or []),
        related_entity_ids=list(related_entity_ids or []),
        related_field_ids=list(related_field_ids or []),
        summary=summary,
        details=details,
        created_at=now_utc(),
    )
