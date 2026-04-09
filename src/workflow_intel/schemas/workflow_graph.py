"""WorkflowGraph schema — DAG of SemanticActions.

Identity model:
  - WorkflowNode.node_id is content-addressed from the underlying
    SemanticAction id (one node per action in v0).
  - WorkflowEdge.edge_id is content-addressed from (from, to, type).
  - WorkflowGraph.id is content-addressed from the full sorted contents
    of the graph, EXCLUDING `created_at`. This makes the graph id stable
    across re-runs over the same set of SemanticActions, regardless of
    when the build happens.

Branch detection in v0 is intentionally minimal: actions are grouped by
recording_id and connected sequentially within each recording. SUBMIT
intents are marked terminal. Multi-recording graphs become multi-component.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import Field, model_validator

from workflow_intel.common.errors import ContractViolation
from workflow_intel.common.hash_utils import compute_id
from workflow_intel.schemas._base import ContentHash, SchemaVer, StrictModel
from workflow_intel.schemas.refs import EntityRef, FieldRef
from workflow_intel.schemas.semantic_action import Intent

WORKFLOW_GRAPH_SCHEMA_VERSION: SchemaVer = "0.8.0"


class EdgeType(str, Enum):
    SEQUENTIAL = "SEQUENTIAL"
    BRANCH = "BRANCH"
    MERGE = "MERGE"


class WorkflowNode(StrictModel):
    schema_version: SchemaVer = WORKFLOW_GRAPH_SCHEMA_VERSION
    node_id: ContentHash  # wn_<hash>
    action_id: ContentHash  # sa_<hash>
    intent: Intent
    label: str = Field(min_length=1, max_length=200)
    entity_ref: Optional[EntityRef] = None
    field_ref: Optional[FieldRef] = None
    is_terminal: bool = False
    sequence_index: int = Field(ge=0)
    recording_id: str = Field(min_length=1)


class WorkflowEdge(StrictModel):
    schema_version: SchemaVer = WORKFLOW_GRAPH_SCHEMA_VERSION
    edge_id: ContentHash  # we_<hash>
    from_node_id: ContentHash
    to_node_id: ContentHash
    type: EdgeType
    condition: Optional[str] = None


class WorkflowGraph(StrictModel):
    schema_version: SchemaVer = WORKFLOW_GRAPH_SCHEMA_VERSION
    id: ContentHash  # wg_<hash>
    nodes: list[WorkflowNode] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    entry_node_ids: list[ContentHash] = Field(default_factory=list)
    terminal_node_ids: list[ContentHash] = Field(default_factory=list)
    source_semantic_action_ids: list[ContentHash] = Field(default_factory=list)
    created_at: datetime
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_id_matches_content(self) -> "WorkflowGraph":
        expected = compute_id("WorkflowGraph", self._id_payload())
        if self.id != expected:
            raise ContractViolation(
                f"WorkflowGraph.id mismatch: stored={self.id} expected={expected}"
            )
        return self

    def _id_payload(self) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        d.pop("id", None)
        # `created_at` is excluded so re-running build_workflow_graph over
        # the same set of SemanticActions produces a byte-identical id.
        d.pop("created_at", None)
        return d


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


def make_node_id(*, action_id: str) -> str:
    """Compute the deterministic node_id for an action."""
    return compute_id("WorkflowNode", {"action_id": action_id})


def make_edge_id(*, from_node_id: str, to_node_id: str, edge_type: EdgeType) -> str:
    """Compute the deterministic edge_id for a (from, to, type) triple."""
    return compute_id(
        "WorkflowEdge",
        {"from": from_node_id, "to": to_node_id, "type": edge_type.value},
    )


def build_workflow_graph(
    *,
    nodes: list[WorkflowNode],
    edges: list[WorkflowEdge],
    entry_node_ids: list[str],
    terminal_node_ids: list[str],
    source_semantic_action_ids: list[str],
    created_at: datetime,
    warnings: list[str],
) -> WorkflowGraph:
    """Construct a WorkflowGraph with a content-addressed id.

    All collections are sorted (by id where applicable) before hashing
    so re-runs over the same input produce the same id.
    """
    sorted_nodes = sorted(nodes, key=lambda n: n.node_id)
    sorted_edges = sorted(edges, key=lambda e: e.edge_id)
    sorted_entries = sorted(set(entry_node_ids))
    sorted_terminals = sorted(set(terminal_node_ids))
    sorted_sources = sorted(set(source_semantic_action_ids))

    placeholder = "wg_" + "0" * 32
    temp = WorkflowGraph.model_construct(
        id=placeholder,
        nodes=sorted_nodes,
        edges=sorted_edges,
        entry_node_ids=sorted_entries,
        terminal_node_ids=sorted_terminals,
        source_semantic_action_ids=sorted_sources,
        created_at=created_at,
        warnings=warnings,
    )
    payload = temp.model_dump(mode="json")
    payload.pop("id", None)
    payload.pop("created_at", None)
    real_id = compute_id("WorkflowGraph", payload)
    return WorkflowGraph(
        id=real_id,
        nodes=sorted_nodes,
        edges=sorted_edges,
        entry_node_ids=sorted_entries,
        terminal_node_ids=sorted_terminals,
        source_semantic_action_ids=sorted_sources,
        created_at=created_at,
        warnings=warnings,
    )
