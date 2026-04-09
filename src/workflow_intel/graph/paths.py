"""Path extraction over a WorkflowGraph.

`extract_paths` walks every entry node via DFS and returns the list of
node-id sequences that reach a terminal (or a dead-end if no terminal
is reachable). Cycles are broken by visited-set tracking. Output size
is bounded by `max_paths`.
"""

from __future__ import annotations

from workflow_intel.schemas.workflow_graph import WorkflowGraph

DEFAULT_MAX_PATHS: int = 64
DEFAULT_MAX_DEPTH: int = 256


def extract_paths(
    graph: WorkflowGraph,
    *,
    max_paths: int = DEFAULT_MAX_PATHS,
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> list[list[str]]:
    """Return all paths from any entry node to any terminal node.

    Each path is a list of node_ids in traversal order. The first id is
    an entry node; the last id is either a terminal node or the last
    node before a dead end / cycle truncation.
    """
    if not graph.entry_node_ids:
        return []

    edges_by_from: dict[str, list[str]] = {}
    for e in graph.edges:
        edges_by_from.setdefault(e.from_node_id, []).append(e.to_node_id)
    # Stable iteration order.
    for from_id in edges_by_from:
        edges_by_from[from_id].sort()

    terminals = set(graph.terminal_node_ids)
    known_nodes = {n.node_id for n in graph.nodes}

    paths: list[list[str]] = []

    def dfs(
        current: str, path: list[str], visited: set[str]
    ) -> None:
        if len(paths) >= max_paths:
            return
        if current in visited:
            paths.append(list(path))
            return
        if len(path) >= max_depth:
            paths.append(list(path))
            return

        path.append(current)
        visited.add(current)

        outgoing = edges_by_from.get(current, [])
        if current in terminals or not outgoing:
            paths.append(list(path))
        else:
            for next_id in outgoing:
                if len(paths) >= max_paths:
                    break
                dfs(next_id, path, visited)

        path.pop()
        visited.remove(current)

    for entry in sorted(set(graph.entry_node_ids)):
        if entry not in known_nodes:
            continue
        dfs(entry, [], set())
        if len(paths) >= max_paths:
            break

    return paths
