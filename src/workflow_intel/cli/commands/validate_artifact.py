"""`workflow-intel validate-artifact` — validate a persisted artifact."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from workflow_intel.registry.schema_registry import SchemaRegistry

console = Console()

# Mapping of schema name → filename prefix, used to auto-detect schema
# when the operator does not pass --schema explicitly.
_PREFIX_TO_SCHEMA = {
    "sa_": "SemanticAction",
    "rt_": "RawTrace",
}


def register(app: typer.Typer) -> None:
    @app.command("validate-artifact")
    def validate_artifact(
        path: Path = typer.Option(..., "--path"),
        schema: Optional[str] = typer.Option(
            None,
            "--schema",
            help="Schema name (SemanticAction|RawTrace|InterpretationManifest). "
            "If omitted, inferred from filename prefix.",
        ),
    ) -> None:
        """Validate that a persisted artifact loads cleanly through the registry."""
        if not path.exists():
            console.print(f"[red]File not found:[/red] {path}")
            raise typer.Exit(code=2)

        schema_name = schema
        if schema_name is None:
            for prefix, name in _PREFIX_TO_SCHEMA.items():
                if path.name.startswith(prefix):
                    schema_name = name
                    break
        if schema_name is None:
            # Default to InterpretationManifest if filename does not match a known prefix.
            schema_name = "InterpretationManifest"

        try:
            obj = SchemaRegistry.load_path(schema_name, path)
        except Exception as e:
            console.print(f"[red]Validation failed[/red] ({schema_name}): {e}")
            raise typer.Exit(code=3) from e

        console.print(
            f"[green]OK[/green] {schema_name} loaded from {path} "
            f"(schema_version={getattr(obj, 'schema_version', '?')})"
        )
        raise typer.Exit(code=0)
