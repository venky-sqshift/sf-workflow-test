"""Reconciler: entity merge, field grouping, source precedence."""

from __future__ import annotations

from workflow_intel.discovery.reconciliation import Reconciler
from workflow_intel.schemas.primitives import SourceRank, TypedValueKind

from tests.discovery._fixtures import (
    make_entity_ref,
    make_field_ref,
    make_navigate_action,
    make_set_field_action,
)


def test_two_actions_with_same_entity_id_merge() -> None:
    entity = make_entity_ref(canonical="example.com/app")
    fld = make_field_ref(entity, label="Name")

    a1 = make_set_field_action(
        sequence_index=0, entity_ref=entity, field_ref=fld, value="Acme"
    )
    a2 = make_set_field_action(
        sequence_index=1, entity_ref=entity, field_ref=fld, value="Globex"
    )

    r = Reconciler()
    r.ingest(a1)
    r.ingest(a2)

    entities = r.entities()
    assert len(entities) == 1
    e = entities[0]
    assert e.entity_id == entity.entity_id
    assert e.observation_count == 2
    assert sorted(e.provenance_refs) == sorted({a1.id, a2.id})


def test_fields_grouped_by_field_id() -> None:
    entity = make_entity_ref()
    fld_name = make_field_ref(entity, label="Name")
    fld_email = make_field_ref(entity, label="Email")

    actions = [
        make_set_field_action(
            sequence_index=0, entity_ref=entity, field_ref=fld_name, value="Acme"
        ),
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=fld_name, value="Acme2"
        ),
        make_set_field_action(
            sequence_index=2, entity_ref=entity, field_ref=fld_email, value="x@y"
        ),
    ]
    r = Reconciler()
    for a in actions:
        r.ingest(a)

    fields = r.fields()
    assert len(fields) == 2
    by_label = {f.canonical_name: f for f in fields}
    assert by_label["Name"].observation_count == 2
    assert by_label["Email"].observation_count == 1


def test_higher_source_rank_wins_canonical_name() -> None:
    """When two facts agree on entity_id but disagree on label, the
    higher-source-rank label should become canonical and the lower-rank
    label should survive as an alias."""
    s4_entity = make_entity_ref(
        canonical="example.com/old", source_rank=SourceRank.S4_LLM_INFERENCE
    )
    # Construct a second entity_ref with the SAME entity_id but a
    # different canonical name and a higher source rank.
    s2_entity = make_entity_ref(
        canonical="example.com/old",  # same canonical → same entity_id
        source_rank=SourceRank.S2_NETWORK,
    )
    # Force the canonical name to differ for the S2 observation by
    # constructing the EntityRef directly with a new name but reusing
    # the entity_id from the synthetic key.
    from workflow_intel.schemas.refs import EntityRef as RefCls

    s2_entity_renamed = RefCls(
        canonical_name="Account",
        entity_id=s2_entity.entity_id,
        adapter="generic_web",
        confidence=0.85,
        source_rank=SourceRank.S2_NETWORK,
    )

    fld = make_field_ref(s4_entity, label="x")

    a1 = make_set_field_action(
        sequence_index=0, entity_ref=s4_entity, field_ref=fld, value="v1"
    )
    a2 = make_set_field_action(
        sequence_index=1,
        entity_ref=s2_entity_renamed,
        field_ref=fld,
        value="v2",
    )

    r = Reconciler()
    r.ingest(a1)
    r.ingest(a2)

    entities = r.entities()
    assert len(entities) == 1
    e = entities[0]
    # Higher source rank wins the canonical slot.
    assert e.canonical_name == "Account"
    # Lower-rank label preserved as an alias.
    alias_names = {a.alias_name for a in e.aliases}
    assert "example.com/old" in alias_names
    # Highest source rank promoted on the entity itself.
    assert e.source_rank == SourceRank.S2_NETWORK
    assert e.is_synthetic is False


def test_navigate_action_creates_url_fallback_entity() -> None:
    a = make_navigate_action(
        sequence_index=0, url="https://example.com/dashboard"
    )
    r = Reconciler()
    r.ingest(a)
    entities = r.entities()
    assert len(entities) == 1
    assert entities[0].url_pattern == "https://example.com/dashboard"
    assert "example.com/dashboard" in entities[0].canonical_name


def test_field_data_type_promotion() -> None:
    entity = make_entity_ref()
    f_string = make_field_ref(
        entity, label="Amount", data_type=TypedValueKind.STRING
    )
    f_currency = make_field_ref(
        entity, label="Amount", data_type=TypedValueKind.CURRENCY
    )

    r = Reconciler()
    r.ingest(
        make_set_field_action(
            sequence_index=0, entity_ref=entity, field_ref=f_string, value="50"
        )
    )
    r.ingest(
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=f_currency, value="50"
        )
    )
    fields = r.fields()
    assert len(fields) == 1
    assert fields[0].data_type == TypedValueKind.CURRENCY


def test_reconciler_handles_action_without_entity_or_field() -> None:
    """An action with neither entity_ref nor field_ref is a no-op."""
    from workflow_intel.schemas.semantic_action import Intent, build_semantic_action

    from tests.discovery._fixtures import (
        BASE_TS,
        RECORDING_ID,
        anchor,
        confidence,
        ev_ref,
    )

    # CONFIRM intent only requires action_label.
    a = build_semantic_action(
        sequence_index=0,
        recording_id=RECORDING_ID,
        timestamp=BASE_TS,
        intent=Intent.CONFIRM,
        confidence=confidence(),
        action_label="ok",
        anchors=[anchor()],
        evidence=[ev_ref()],
        raw_event_ids=["rv_" + "0" * 32],
        interpreter_version="0.6.1",
    )

    r = Reconciler()
    r.ingest(a)
    assert r.entities() == []
    assert r.fields() == []
