"""`workflow-intel report` — STUBBED."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

console = Console()


def register(app: typer.Typer) -> None:
    @app.command("report")
    def report(
        run: str = typer.Option(..., "--run"),  # noqa: ARG001
        project: Path = typer.Option(  # noqa: ARG001
            Path("./workflow-intel-project"), "--project"
        ),
        format: str = typer.Option("both", "--format"),  # noqa: ARG001, A002
        llm_summary: bool = typer.Option(  # noqa: ARG001
            False, "--llm-summary/--no-llm-summary"
        ),
    ) -> None:
        """Render an HTML+JSON report for a run."""
        console.print(
            "[yellow]report[/yellow] not yet implemented (deferred to Reporter slice)."
        )
        raise typer.Exit(code=0)
