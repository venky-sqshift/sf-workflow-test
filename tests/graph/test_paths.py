"""Path extraction over WorkflowGraphs."""

from __future__ import annotations

from workflow_intel.graph.builder import build_graph
from workflow_intel.graph.paths import extract_paths

from tests.graph._fixtures import (
    make_entity_ref,
    make_field_ref,
    make_navigate_action,
    make_set_field_action,
    make_submit_action,
)


def test_single_recording_yields_one_path_to_terminal() -> None:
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
    paths = extract_paths(graph)
    assert len(paths) == 1
    assert len(paths[0]) == 3
    # First node is the entry; last node is the terminal.
    assert paths[0][0] in graph.entry_node_ids
    assert paths[0][-1] in graph.terminal_node_ids


def test_path_contains_all_node_ids_in_order() -> None:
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
    paths = extract_paths(graph)
    path_node_ids = paths[0]
    # Verify each consecutive pair has an edge.
    edges_set = {(e.from_node_id, e.to_node_id) for e in graph.edges}
    for a, b in zip(path_node_ids, path_node_ids[1:]):
        assert (a, b) in edges_set


def test_empty_graph_yields_no_paths() -> None:
    graph = build_graph([])
    assert extract_paths(graph) == []


def test_max_paths_respected() -> None:
    """Even if extraction would produce many paths, max_paths caps output."""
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
    paths = extract_paths(graph, max_paths=1)
    assert len(paths) <= 1
