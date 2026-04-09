"""`workflow-intel rebind` — replace synthetic refs with reconciled facts.

Reads all SemanticActions under <project>/semantic_actions/, matches each
against the supplied DomainModelVersion, and writes rebound copies under
<project>/semantic_actions_rebound/. Original artifacts are NOT modified.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from workflow_intel.discovery.rebind import RebindEngine
from workflow_intel.registry.schema_registry import SchemaRegistry

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("rebind")
    def rebind(
        domain_model: str = typer.Option(
            ...,
            "--domain-model",
            help="dm_<hash> id of the DomainModelVersion to rebind against.",
        ),
        project: Path = typer.Option(
            Path("./workflow-intel-project"), "--project"
        ),
    ) -> None:
        """Rebind SemanticActions to a chosen DomainModelVersion."""
        if not project.exists():
            console.print(f"[red]Project not found:[/red] {project}")
            raise typer.Exit(code=2)

        dm_path = project / "domain_models" / f"{domain_model}.json"
        if not dm_path.exists():
            console.print(f"[red]DomainModelVersion not found:[/red] {dm_path}")
            raise typer.Exit(code=2)

        try:
            dm = SchemaRegistry.load_path("DomainModelVersion", dm_path)
        except Exception as e:
            console.print(f"[red]Failed to load domain model[/red]: {e}")
            raise typer.Exit(code=3) from e

        engine = RebindEngine(project_dir=project, domain_model=dm)
        try:
            result = engine.run()
        except Exception as e:
            console.print(f"[red]Rebind failed[/red]: {e}")
            raise typer.Exit(code=4) from e

        m = result.manifest
        console.print()
        console.print("[bold green]Rebind complete[/bold green]")
        console.print(f"  rebind_id            : {m.rebind_id}")
        console.print(f"  source_domain_model  : {m.source_domain_model_id}")
        console.print(f"  actions_examined     : {m.actions_examined}")
        console.print(f"  actions_rebound      : {m.actions_rebound}")
        console.print(f"  actions_unchanged    : {m.actions_unchanged}")
        console.print(f"  skipped (unsafe)     : {m.actions_skipped_unsafe}")
        console.print(f"  ambiguities_emitted  : {m.ambiguities_emitted}")
        console.print(f"  manifest written to  : {result.manifest_path}")
        if result.rebound_paths:
            console.print(
                f"  rebound actions      : {result.rebound_paths[0].parent}/"
            )
        if m.warnings:
            console.print()
            console.print("[yellow]Warnings:[/yellow]")
            for w in m.warnings[:10]:
                console.print(f"  - {w}")
        raise typer.Exit(code=0)
