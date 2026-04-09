"""`workflow-intel migrate-artifact` — STUBBED."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("migrate-artifact")
    def migrate_artifact(
        path: Path = typer.Option(..., "--path"),  # noqa: ARG001
        in_place: bool = typer.Option(False, "--in-place"),  # noqa: ARG001
        out: Optional[Path] = typer.Option(None, "--out"),  # noqa: ARG001
        dry_run: bool = typer.Option(False, "--dry-run"),  # noqa: ARG001
    ) -> None:
        """Migrate a persisted artifact to the latest schema version."""
        console.print(
            "[yellow]migrate-artifact[/yellow] not yet implemented "
            "(no migrations registered in v0.6.1)."
        )
        raise typer.Exit(code=0)
