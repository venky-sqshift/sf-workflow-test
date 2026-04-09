"""WorkflowGraph builder — turn a list of SemanticActions into a graph.

Construction rules (v0):

  1. Each SemanticAction → exactly one WorkflowNode. The node_id is
     content-addressed from the action_id.
  2. Actions are grouped by `recording_id`, then sorted within each
     recording by `sequence_index`. Sequential edges connect
     consecutive nodes within a recording. Multi-recording inputs
     produce a graph with disconnected components (one per recording).
  3. Terminal nodes:
       - any node whose intent is SUBMIT, OR
       - the last node of each recording.
  4. Entry nodes: the first node of each recording.
  5. Branch detection: deferred. v0 emits only SEQUENTIAL edges.

The builder is a pure function over `list[SemanticAction]`. CLI loading
(including the "prefer rebound when present" rule) lives in this module
as `load_actions_from_project`.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from workflow_intel.common.canonical_json import canonical_dumps
from workflow_intel.common.clock import now_utc
from workflow_intel.registry.schema_registry import SchemaRegistry
from workflow_intel.schemas.semantic_action import Intent, SemanticAction
from workflow_intel.schemas.workflow_graph import (
    EdgeType,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNode,
    build_workflow_graph,
    make_edge_id,
    make_node_id,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pure builder
# ---------------------------------------------------------------------------


def build_graph(actions: list[SemanticAction]) -> WorkflowGraph:
    """Build a WorkflowGraph from the given SemanticActions.

    Returns an empty graph (with a warning) when `actions` is empty.
    """
    warnings: list[str] = []
    nodes: list[WorkflowNode] = []
    edges: list[WorkflowEdge] = []
    entry_ids: list[str] = []
    terminal_ids: list[str] = []
    source_ids: list[str] = []

    if not actions:
        warnings.append("no actions supplied; emitting empty graph")
        return build_workflow_graph(
            nodes=nodes,
            edges=edges,
            entry_node_ids=entry_ids,
            terminal_node_ids=terminal_ids,
            source_semantic_action_ids=source_ids,
            created_at=now_utc(),
            warnings=warnings,
        )

    # Group by recording, then sort by sequence_index for stable order.
    by_recording: dict[str, list[SemanticAction]] = {}
    for a in actions:
        by_recording.setdefault(a.recording_id, []).append(a)
        source_ids.append(a.id)

    for rid in by_recording:
        by_recording[rid].sort(key=lambda a: a.sequence_index)

    for rid in sorted(by_recording.keys()):
        recording_actions = by_recording[rid]
        seen_indices: set[int] = set()
        recording_nodes: list[WorkflowNode] = []

        for a in recording_actions:
            if a.sequence_index in seen_indices:
                warnings.append(
                    f"recording {rid}: duplicate sequence_index "
                    f"{a.sequence_index} (action {a.id}) — skipping"
                )
                continue
            seen_indices.add(a.sequence_index)
            recording_nodes.append(_node_for(a))

        if not recording_nodes:
            continue

        # Mark terminals: any SUBMIT, plus the very last node.
        last_idx = len(recording_nodes) - 1
        rebuilt: list[WorkflowNode] = []
        for i, n in enumerate(recording_nodes):
            is_terminal = n.intent == Intent.SUBMIT or i == last_idx
            if is_terminal != n.is_terminal:
                rebuilt.append(_with_terminal(n, is_terminal))
            else:
                rebuilt.append(n)
        recording_nodes = rebuilt
        nodes.extend(recording_nodes)

        # Entry = first action of the recording.
        entry_ids.append(recording_nodes[0].node_id)

        for n in recording_nodes:
            if n.is_terminal and n.node_id not in terminal_ids:
                terminal_ids.append(n.node_id)

        # Sequential edges between consecutive nodes.
        for i in range(len(recording_nodes) - 1):
            edges.append(
                _edge_for(
                    from_node=recording_nodes[i],
                    to_node=recording_nodes[i + 1],
                    edge_type=EdgeType.SEQUENTIAL,
                )
            )

    return build_workflow_graph(
        nodes=nodes,
        edges=edges,
        entry_node_ids=entry_ids,
        terminal_node_ids=terminal_ids,
        source_semantic_action_ids=source_ids,
        created_at=now_utc(),
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Project loading (with "prefer rebound when present" rule)
# ---------------------------------------------------------------------------


def load_actions_from_project(
    project_dir: Path,
    *,
    interpretation_id: Optional[str] = None,
) -> list[SemanticAction]:
    """Load SemanticActions from a project, preferring rebound versions.

    Strategy:
      1. Load every action from `<project>/semantic_actions/`.
      2. If `<project>/semantic_actions_rebound/` exists, load those too
         and replace originals whose `(recording_id, sequence_index)`
         pair matches a rebound action.
      3. If `interpretation_id` is given, restrict to actions referenced
         by that manifest.
    """
    sa_dir = project_dir / "semantic_actions"
    if not sa_dir.exists():
        return []

    originals: list[SemanticAction] = []
    for path in sorted(sa_dir.glob("sa_*.json")):
        try:
            loaded = SchemaRegistry.load_path("SemanticAction", path)
        except Exception as e:
            log.warning("failed to load %s: %s", path, e)
            continue
        assert isinstance(loaded, SemanticAction)
        originals.append(loaded)

    # Optional: restrict by interpretation manifest.
    if interpretation_id is not None:
        manifest_path = (
            project_dir / "interpretations" / f"{interpretation_id}.json"
        )
        if manifest_path.exists():
            manifest = SchemaRegistry.load_path(
                "InterpretationManifest", manifest_path
            )
            allowed_ids = set(manifest.semantic_action_ids)  # type: ignore[attr-defined]
            originals = [a for a in originals if a.id in allowed_ids]
        else:
            log.warning("interpretation %s not found; using all actions", interpretation_id)

    rebound_dir = project_dir / "semantic_actions_rebound"
    if not rebound_dir.exists():
        return originals

    rebound_map: dict[tuple[str, int], SemanticAction] = {}
    for path in sorted(rebound_dir.glob("sa_*.json")):
        try:
            loaded = SchemaRegistry.load_path("SemanticAction", path)
        except Exception as e:
            log.warning("failed to load rebound %s: %s", path, e)
            continue
        assert isinstance(loaded, SemanticAction)
        rebound_map[(loaded.recording_id, loaded.sequence_index)] = loaded

    if not rebound_map:
        return originals

    merged: list[SemanticAction] = []
    for a in originals:
        replacement = rebound_map.get((a.recording_id, a.sequence_index))
        merged.append(replacement if replacement is not None else a)
    return merged


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def write_graph(graph: WorkflowGraph, project_dir: Path) -> Path:
    out = project_dir / "workflow_graphs"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{graph.id}.json"
    path.write_text(
        canonical_dumps(SchemaRegistry.dump(graph)), encoding="utf-8"
    )
    return path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _node_for(action: SemanticAction) -> WorkflowNode:
    label = (action.action_label or action.intent.value)[:200]
    return WorkflowNode(
        node_id=make_node_id(action_id=action.id),
        action_id=action.id,
        intent=action.intent,
        label=label,
        entity_ref=action.entity_ref,
        field_ref=action.field_ref,
        is_terminal=False,
        sequence_index=action.sequence_index,
        recording_id=action.recording_id,
    )


def _with_terminal(node: WorkflowNode, is_terminal: bool) -> WorkflowNode:
    return WorkflowNode(
        schema_version=node.schema_version,
        node_id=node.node_id,
        action_id=node.action_id,
        intent=node.intent,
        label=node.label,
        entity_ref=node.entity_ref,
        field_ref=node.field_ref,
        is_terminal=is_terminal,
        sequence_index=node.sequence_index,
        recording_id=node.recording_id,
    )


def _edge_for(
    *,
    from_node: WorkflowNode,
    to_node: WorkflowNode,
    edge_type: EdgeType,
) -> WorkflowEdge:
    return WorkflowEdge(
        edge_id=make_edge_id(
            from_node_id=from_node.node_id,
            to_node_id=to_node.node_id,
            edge_type=edge_type,
        ),
        from_node_id=from_node.node_id,
        to_node_id=to_node.node_id,
        type=edge_type,
        condition=None,
    )
