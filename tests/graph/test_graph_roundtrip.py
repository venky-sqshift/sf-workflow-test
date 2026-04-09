"""Graph round-trip via SchemaRegistry + CLI smoke."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from workflow_intel.cli.main import app
from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.graph.builder import build_graph, write_graph
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.semantic_action import SemanticAction

from tests.graph._fixtures import (
    make_entity_ref,
    make_field_ref,
    make_navigate_action,
    make_set_field_action,
    make_submit_action,
)


def _make_actions():
    entity = make_entity_ref()
    fld = make_field_ref(entity, label="Name")
    return [
        make_navigate_action(sequence_index=0, url="https://example.com/app"),
        make_set_field_action(
            sequence_index=1, entity_ref=entity, field_ref=fld, value="Acme"
        ),
        make_submit_action(sequence_index=2, entity_ref=entity),
    ]


def test_graph_round_trips_through_schema_registry(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()

    graph = build_graph(_make_actions())
    path = write_graph(graph, project)

    loaded = SchemaRegistry.load_path("WorkflowGraph", path)
    assert loaded.id == graph.id
    assert len(loaded.nodes) == len(graph.nodes)
    assert len(loaded.edges) == len(graph.edges)
    assert loaded.entry_node_ids == graph.entry_node_ids
    assert loaded.terminal_node_ids == graph.terminal_node_ids


def test_passing_id_directly_is_rejected(tmp_path: Path) -> None:
    """Direct construction with mismatched id is caught by the validator."""
    import pytest

    from workflow_intel.common.errors import ContractViolation
    from workflow_intel.schemas.workflow_graph import WorkflowGraph

    from datetime import datetime, timezone

    with pytest.raises(ContractViolation):
        WorkflowGraph(
            id="wg_" + "0" * 32,
            nodes=[],
            edges=[],
            entry_node_ids=[],
            terminal_node_ids=[],
            source_semantic_action_ids=[],
            created_at=datetime(2026, 4, 8, tzinfo=timezone.utc),
            warnings=[],
        )


def test_cli_build_graph_runs_end_to_end(tmp_path: Path) -> None:
    project = tmp_path / "project"
    sa_dir = project / "semantic_actions"
    sa_dir.mkdir(parents=True)

    # Persist a few SemanticActions through the registry path.
    for action in _make_actions():
        assert isinstance(action, SemanticAction)
        path = sa_dir / f"{action.id}.json"
        path.write_text(
            canonical_dumps(SchemaRegistry.dump(action)), encoding="utf-8"
        )

    runner = CliRunner()
    result = runner.invoke(
        app, ["build-graph", "--project", str(project)]
    )
    assert result.exit_code == 0, result.stdout
    assert "Graph built" in result.stdout
    graphs = list((project / "workflow_graphs").glob("wg_*.json"))
    assert len(graphs) == 1
