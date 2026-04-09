"""Entity & field reconciliation from a stream of SemanticActions.

The reconciler is single-pass and additive: feed it SemanticActions one
by one via `ingest()`, then call `entities()` / `fields()` / `warnings()`
to materialize the result.

Source precedence is enforced via `confidence_engine.rank_value`. Higher-
ranked sources override lower-ranked ones for canonical naming, but the
lower-ranked names are preserved as aliases — we never discard data.

Discovery v0 only sees S4 (LLM_INFERENCE) facts because the interpreter
synthesizes all entity_refs and field_refs. The precedence machinery is
nonetheless wired so that future Discovery slices (which can ingest
adapter metadata at S1/S2) plug in without changes here.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse

from workflow_intel.common.hash_utils import compute_id
from workflow_intel.discovery.confidence_engine import (
    higher_rank,
    rank_value,
    score_confidence,
    state_for,
)
from workflow_intel.schemas.domain_model import (
    DomainField,
    Entity,
    EntityAlias,
    FieldAlias,
)
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind
from workflow_intel.schemas.semantic_action import SemanticAction


# ---------------------------------------------------------------------------
# Internal accumulators
# ---------------------------------------------------------------------------


@dataclass
class _EntityAccum:
    entity_id: str
    name_counts: Counter[str] = field(default_factory=Counter)
    name_source: dict[str, SourceRank] = field(default_factory=dict)
    observation_count: int = 0
    provenance: list[str] = field(default_factory=list)
    adapter: Optional[str] = None
    url_pattern: Optional[str] = None
    highest_source_rank: SourceRank = SourceRank.S4_LLM_INFERENCE
    is_synthetic: bool = True


@dataclass
class _FieldAccum:
    field_id: str
    entity_id: str
    label_counts: Counter[str] = field(default_factory=Counter)
    label_source: dict[str, SourceRank] = field(default_factory=dict)
    data_type: TypedValueKind = TypedValueKind.NULL
    observation_count: int = 0
    provenance: list[str] = field(default_factory=list)
    highest_source_rank: SourceRank = SourceRank.S4_LLM_INFERENCE
    is_synthetic: bool = True


# ---------------------------------------------------------------------------
# Reconciler
# ---------------------------------------------------------------------------


class Reconciler:
    def __init__(self, *, default_adapter: str = "generic_web") -> None:
        self.default_adapter = default_adapter
        self._entities: dict[str, _EntityAccum] = {}
        self._fields: dict[str, _FieldAccum] = {}
        self._warnings: list[str] = []

    # ---- ingestion -----------------------------------------------------------

    def ingest(self, action: SemanticAction) -> None:
        """Add one SemanticAction's contributions to the model."""
        # Entity contribution: prefer the explicit entity_ref; fall back to
        # the action's URL when none is present (e.g., NAVIGATE actions).
        if action.entity_ref is not None:
            self._absorb_entity_ref(action)
        elif action.target_url:
            self._absorb_url_entity(action)

        # Field contribution: only when the action carries a field_ref.
        if action.field_ref is not None:
            self._absorb_field_ref(action)

    def _absorb_entity_ref(self, action: SemanticAction) -> None:
        ref = action.entity_ref
        assert ref is not None
        is_synthetic = ref.source_rank == SourceRank.S4_LLM_INFERENCE
        self._upsert_entity(
            entity_id=ref.entity_id,
            canonical_name=ref.canonical_name,
            source_rank=ref.source_rank,
            adapter=ref.adapter or self.default_adapter,
            url_pattern=action.target_url,
            provenance_id=action.id,
            is_synthetic=is_synthetic,
        )

    def _absorb_url_entity(self, action: SemanticAction) -> None:
        url = action.target_url
        if not url:
            return
        adapter = self.default_adapter
        eid, canonical = _entity_id_from_url(url, adapter)
        self._upsert_entity(
            entity_id=eid,
            canonical_name=canonical,
            source_rank=SourceRank.S4_LLM_INFERENCE,
            adapter=adapter,
            url_pattern=url,
            provenance_id=action.id,
            is_synthetic=True,
        )

    def _absorb_field_ref(self, action: SemanticAction) -> None:
        fref = action.field_ref
        assert fref is not None
        is_synthetic = fref.source_rank == SourceRank.S4_LLM_INFERENCE
        acc = self._fields.get(fref.field_id)
        if acc is None:
            acc = _FieldAccum(
                field_id=fref.field_id,
                entity_id=fref.entity_id,
                data_type=fref.data_type,
                highest_source_rank=fref.source_rank,
                is_synthetic=is_synthetic,
            )
            self._fields[fref.field_id] = acc

        acc.label_counts[fref.canonical_name] += 1
        # Record the highest rank that proposed this label.
        prev_rank = acc.label_source.get(fref.canonical_name)
        acc.label_source[fref.canonical_name] = (
            fref.source_rank if prev_rank is None else higher_rank(prev_rank, fref.source_rank)
        )
        acc.observation_count += 1
        acc.provenance.append(action.id)

        # Source precedence on the field as a whole.
        if rank_value(fref.source_rank) > rank_value(acc.highest_source_rank):
            acc.highest_source_rank = fref.source_rank
            acc.is_synthetic = False

        # Type promotion: a richer (non-NULL, non-STRING) type wins.
        if acc.data_type == TypedValueKind.NULL:
            acc.data_type = fref.data_type
        elif (
            acc.data_type == TypedValueKind.STRING
            and fref.data_type
            not in (TypedValueKind.NULL, TypedValueKind.STRING)
        ):
            acc.data_type = fref.data_type

    def _upsert_entity(
        self,
        *,
        entity_id: str,
        canonical_name: str,
        source_rank: SourceRank,
        adapter: Optional[str],
        url_pattern: Optional[str],
        provenance_id: str,
        is_synthetic: bool,
    ) -> None:
        acc = self._entities.get(entity_id)
        if acc is None:
            acc = _EntityAccum(
                entity_id=entity_id,
                adapter=adapter,
                url_pattern=url_pattern,
                highest_source_rank=source_rank,
                is_synthetic=is_synthetic,
            )
            self._entities[entity_id] = acc

        acc.name_counts[canonical_name] += 1
        prev_rank = acc.name_source.get(canonical_name)
        acc.name_source[canonical_name] = (
            source_rank if prev_rank is None else higher_rank(prev_rank, source_rank)
        )
        acc.observation_count += 1
        acc.provenance.append(provenance_id)

        # Adapter / url_pattern: only fill in when missing or when a higher
        # rank arrives. Lower-rank values are preserved if nothing better
        # has been seen.
        if acc.adapter is None and adapter is not None:
            acc.adapter = adapter
        if acc.url_pattern is None and url_pattern is not None:
            acc.url_pattern = url_pattern

        if rank_value(source_rank) > rank_value(acc.highest_source_rank):
            acc.highest_source_rank = source_rank
            acc.is_synthetic = False

    # ---- materialization -----------------------------------------------------

    def entities(self) -> list[Entity]:
        out: list[Entity] = []
        for acc in sorted(self._entities.values(), key=lambda x: x.entity_id):
            canonical = _winning_label(acc.name_counts, acc.name_source)
            confidence = score_confidence(
                source_rank=acc.highest_source_rank,
                observation_count=acc.observation_count,
                is_synthetic=acc.is_synthetic,
            )
            state = state_for(
                confidence=confidence,
                observation_count=acc.observation_count,
            )
            aliases = [
                EntityAlias(
                    alias_name=name,
                    source_rank=acc.name_source.get(
                        name, acc.highest_source_rank
                    ),
                    confidence=round(confidence * 0.7, 6),
                    observation_count=count,
                )
                for name, count in acc.name_counts.most_common()
                if name != canonical
            ]
            out.append(
                Entity(
                    entity_id=acc.entity_id,
                    canonical_name=canonical,
                    aliases=aliases,
                    state=state,
                    confidence=confidence,
                    source_rank=acc.highest_source_rank,
                    observation_count=acc.observation_count,
                    provenance_refs=sorted(set(acc.provenance)),
                    adapter=acc.adapter,
                    url_pattern=acc.url_pattern,
                    is_synthetic=acc.is_synthetic,
                )
            )
        return out

    def fields(self) -> list[DomainField]:
        out: list[DomainField] = []
        for acc in sorted(self._fields.values(), key=lambda x: x.field_id):
            canonical = _winning_label(acc.label_counts, acc.label_source)
            confidence = score_confidence(
                source_rank=acc.highest_source_rank,
                observation_count=acc.observation_count,
                is_synthetic=acc.is_synthetic,
            )
            state = state_for(
                confidence=confidence,
                observation_count=acc.observation_count,
            )
            aliases = [
                FieldAlias(
                    alias_name=name,
                    source_rank=acc.label_source.get(
                        name, acc.highest_source_rank
                    ),
                    confidence=round(confidence * 0.7, 6),
                    observation_count=count,
                )
                for name, count in acc.label_counts.most_common()
                if name != canonical
            ]
            data_type = (
                acc.data_type
                if acc.data_type != TypedValueKind.NULL
                else TypedValueKind.STRING
            )
            out.append(
                DomainField(
                    field_id=acc.field_id,
                    entity_id=acc.entity_id,
                    canonical_name=canonical,
                    aliases=aliases,
                    data_type=data_type,
                    state=state,
                    confidence=confidence,
                    source_rank=acc.highest_source_rank,
                    observation_count=acc.observation_count,
                    provenance_refs=sorted(set(acc.provenance)),
                    is_synthetic=acc.is_synthetic,
                )
            )
        return out

    def warnings(self) -> list[str]:
        return list(self._warnings)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _winning_label(
    counts: Counter[str], source_map: dict[str, SourceRank]
) -> str:
    """Pick the canonical label.

    Tie-break: highest source rank first, then highest observation count,
    then lexicographic ordering for full determinism.
    """
    if not counts:
        return "unknown"

    def _key(name: str) -> tuple[int, int, str]:
        # Higher rank → higher value. Higher count → higher value. Negate
        # the name string by reversing the comparison via tuple ordering.
        rank = source_map.get(name, SourceRank.S4_LLM_INFERENCE)
        return (rank_value(rank), counts[name], name)

    # Pick the *largest* key under the tuple ordering above; for the name
    # tiebreaker we want lexicographically smallest, so handle that
    # explicitly.
    best: Optional[str] = None
    best_key: Optional[tuple[int, int]] = None
    for name in counts:
        rank = source_map.get(name, SourceRank.S4_LLM_INFERENCE)
        k = (rank_value(rank), counts[name])
        if (
            best is None
            or k > best_key
            or (k == best_key and name < best)
        ):
            best = name
            best_key = k
    assert best is not None
    return best


def _entity_id_from_url(url: str, adapter: str) -> tuple[str, str]:
    """Compute the synthetic entity_id + canonical name for a URL.

    Mirrors `workflow_intel.interpreter.pipeline._synthetic_entity` so
    URL-fallback entities collide (and merge) with interpreter-produced
    synthetic entities for the same URL+adapter.
    """
    parsed = urlparse(url or "")
    canonical = ((parsed.hostname or "unknown") + (parsed.path or "/"))[:200]
    eid = compute_id("Entity", {"synthetic": canonical, "adapter": adapter})
    return eid, canonical
