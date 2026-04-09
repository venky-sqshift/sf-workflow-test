"""Workflow graph builder tests."""

from __future__ import annotations

from workflow_intel.graph.builder import build_graph
from workflow_intel.schemas.semantic_action import Intent
from workflow_intel.schemas.workflow_graph import EdgeType

from tests.graph._fixtures import (
    make_entity_ref,
    make_field_ref,
    make_navigate_action,
    make_set_field_action,
    make_submit_action,
)


def test_three_actions_produce_three_nodes_two_edges() -> None:
    entity = make_entity_ref()
    fld = make_field_ref(entity, label="Name")
    actions = [
        make_navigate_action(sequence_index=0, url="https://example.com/app"),
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=fld, value="Acme"
        ),
        make_submit_action(sequence_index=2, entity_ref=entity),
    ]
    graph = build_graph(actions)
    assert len(graph.nodes) == 3
    assert len(graph.edges) == 2
    # All edges sequential.
    assert all(e.type == EdgeType.SEQUENTIAL for e in graph.edges)
    # Single entry, single recording.
    assert len(graph.entry_node_ids) == 1


def test_submit_intent_marked_terminal() -> None:
    entity = make_entity_ref()
    actions = [
        make_navigate_action(sequence_index=0, url="https://example.com/app"),
        make_submit_action(sequence_index=1, entity_ref=entity),
    ]
    graph = build_graph(actions)
    submit_node = next(n for n in graph.nodes if n.intent == Intent.SUBMIT)
    assert submit_node.is_terminal is True
    assert submit_node.node_id in graph.terminal_node_ids


def test_last_node_marked_terminal_even_without_submit() -> None:
    entity = make_entity_ref()
    fld = make_field_ref(entity, label="Name")
    actions = [
        make_navigate_action(sequence_index=0, url="https://example.com/app"),
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=fld, value="Acme"
        ),
    ]
    graph = build_graph(actions)
    # The last node by sequence_index should be terminal.
    last_node = max(graph.nodes, key=lambda n: n.sequence_index)
    assert last_node.is_terminal is True
    assert last_node.node_id in graph.terminal_node_ids


def test_node_label_falls_back_to_intent_when_no_action_label() -> None:
    entity = make_entity_ref()
    fld = make_field_ref(entity, label="Name")
    actions = [
        make_set_field_action(
            sequence_index=0, entity_ref=entity, field_ref=fld, value="Acme"
        ),
    ]
    graph = build_graph(actions)
    assert graph.nodes[0].label == "SET_FIELD"


def test_empty_actions_produces_empty_graph_with_warning() -> None:
    graph = build_graph([])
    assert graph.nodes == []
    assert graph.edges == []
    assert graph.warnings  # warning emitted
    assert "no actions" in graph.warnings[0]


def test_builder_is_deterministic_for_identical_input() -> None:
    """Modulo `created_at`, the same input must produce the same id."""
    entity = make_entity_ref()
    fld = make_field_ref(entity, label="Name")
    actions = [
        make_navigate_action(sequence_index=0, url="https://example.com/app"),
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=fld, value="Acme"
        ),
        make_submit_action(sequence_index=2, entity_ref=entity),
    ]
    g1 = build_graph(actions)
    g2 = build_graph(actions)
    # `created_at` is excluded from the hash, so ids match exactly.
    assert g1.id == g2.id


def test_edge_ids_are_content_addressed() -> None:
    entity = make_entity_ref()
    fld = make_field_ref(entity, label="Name")
    actions = [
        make_navigate_action(sequence_index=0, url="https://example.com/app"),
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=fld, value="Acme"
        ),
    ]
    graph = build_graph(actions)
    for edge in graph.edges:
        assert edge.edge_id.startswith("we_")
    for node in graph.nodes:
        assert node.node_id.startswith("wn_")
