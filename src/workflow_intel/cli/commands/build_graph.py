"""`workflow-intel build-graph` — build a WorkflowGraph from SemanticActions.

Loads all SemanticActions in the project (preferring rebound versions
when present) and builds one WorkflowGraph. Persists to
<project>/workflow_graphs/wg_<hash>.json.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from workflow_intel.graph.builder import (
    build_graph,
    load_actions_from_project,
    write_graph,
)
from workflow_intel.graph.paths import extract_paths

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("build-graph")
    def build_graph_cmd(
        project: Path = typer.Option(
            Path("./workflow-intel-project"), "--project"
        ),
        interpretation: Optional[str] = typer.Option(
            None,
            "--interpretation",
            help="Optional: restrict to actions referenced by this interpretation id.",
        ),
        max_paths: int = typer.Option(
            64,
            "--max-paths",
            help="Maximum number of paths to enumerate.",
        ),
    ) -> None:
        """Build a WorkflowGraph from SemanticActions in the project."""
        if not project.exists():
            console.print(f"[red]Project not found:[/red] {project}")
            raise typer.Exit(code=2)

        actions = load_actions_from_project(
            project, interpretation_id=interpretation
        )
        if not actions:
            console.print(
                "[yellow]No SemanticActions found in project. "
                "Run `workflow-intel interpret` first.[/yellow]"
            )
            raise typer.Exit(code=2)

        graph = build_graph(actions)
        path = write_graph(graph, project)
        paths = extract_paths(graph, max_paths=max_paths)

        console.print()
        console.print("[bold green]Graph built[/bold green]")
        console.print(f"  graph_id      : {graph.id}")
        console.print(f"  source actions: {len(actions)}")
        console.print(f"  nodes         : {len(graph.nodes)}")
        console.print(f"  edges         : {len(graph.edges)}")
        console.print(f"  entry_nodes   : {len(graph.entry_node_ids)}")
        console.print(f"  terminal_nodes: {len(graph.terminal_node_ids)}")
        console.print(f"  paths         : {len(paths)}")
        console.print(f"  warnings      : {len(graph.warnings)}")
        console.print(f"  written to    : {path}")
        if graph.warnings:
            console.print()
            console.print("[yellow]Warnings:[/yellow]")
            for w in graph.warnings[:10]:
                console.print(f"  - {w}")
        raise typer.Exit(code=0)
