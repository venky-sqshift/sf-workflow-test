"""`workflow-intel discover` — build a DomainModelVersion + ambiguities.

v0.7b extends discover to also run ambiguity detection (LOW_CONFIDENCE
and NAME_CONFLICT rules) and persist the resulting items to
<project>/ambiguities/. Use `workflow-intel inbox` to inspect them and
`workflow-intel rebind` to apply safe rebindings.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from workflow_intel.discovery.domain_model_builder import DomainModelBuilder

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("discover")
    def discover(
        interpretation: list[str] = typer.Option(  # noqa: B008
            ...,
            "--interpretation",
            help="Interpretation id (repeat to merge multiple).",
        ),
        project: Path = typer.Option(
            Path("./workflow-intel-project"), "--project"
        ),
        adapter: str = typer.Option("generic_web", "--adapter"),
        parent: Optional[str] = typer.Option(
            None,
            "--parent",
            help="Optional dm_<hash> id to record as the parent version.",
        ),
        sync_metadata: bool = typer.Option(  # noqa: ARG001
            False,
            "--sync-metadata/--no-sync-metadata",
            help="Reserved for adapter metadata sync (no-op in v0.7).",
        ),
        emit_ambiguities: bool = typer.Option(
            True,
            "--ambiguities/--no-ambiguities",
            help="Detect and persist ambiguity items to <project>/ambiguities/.",
        ),
    ) -> None:
        """Build a DomainModelVersion from one or more interpretations."""
        if not project.exists():
            console.print(f"[red]Project not found:[/red] {project}")
            raise typer.Exit(code=2)

        builder = DomainModelBuilder(
            project_dir=project, default_adapter=adapter
        )
        try:
            result = builder.build(
                interpretation_ids=list(interpretation),
                parent_id=parent,
                emit_ambiguities=emit_ambiguities,
            )
        except Exception as e:
            console.print(f"[red]Discovery failed[/red]: {e}")
            raise typer.Exit(code=4) from e

        dm = result.domain_model
        console.print()
        console.print("[bold green]Discovery complete[/bold green]")
        console.print(f"  domain_model_id   : {dm.id}")
        console.print(f"  parent_id         : {dm.parent_id or '—'}")
        console.print(f"  manifests loaded  : {result.loaded_manifest_count}")
        console.print(f"  actions loaded    : {result.loaded_action_count}")
        console.print(f"  entities          : {len(dm.entities)}")
        console.print(f"  fields            : {len(dm.fields)}")
        console.print(f"  relationships     : {len(dm.relationships)}")
        console.print(f"  warnings          : {len(dm.warnings)}")
        console.print(f"  ambiguities       : {len(result.ambiguities)}")
        console.print(f"  written to        : {result.domain_model_path}")
        if result.ambiguities:
            console.print()
            console.print(
                "[yellow]Ambiguities detected[/yellow] — run "
                "[bold]workflow-intel inbox[/bold] to inspect."
            )
        raise typer.Exit(code=0)
